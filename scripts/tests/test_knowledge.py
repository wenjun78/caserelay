import json,sys,unittest,subprocess,tempfile,shutil
from pathlib import Path
import knowledge as k

class Knowledge(unittest.TestCase):
 def setUp(self):
    box=tempfile.TemporaryDirectory()
    self.addCleanup(box.cleanup)
    self.dir=Path(box.name)
    self.source=k.REF/'knowledge-sample'
    self.cards,self.report=k.compile_cards(self.source)
    self.out=self.dir/'index.html'
    k.write_index(self.cards,self.out,False)
 def run_cli(self,*args,fail=False):
    cmd=subprocess.run([sys.executable,'-X','utf8','-B',k.__file__,*args],capture_output=True,text=True,encoding='utf-8')
    if fail:
        self.assertNotEqual(cmd.returncode,0)
        return cmd.stderr
    self.assertEqual(cmd.returncode,0,cmd.stderr)
    return json.loads(cmd.stdout)
 def ticket(self,text,fn='OPS-180.txt'):
    d=self.dir/'batch'
    d.mkdir(exist_ok=True)
    (d/fn).write_text(text, encoding='utf-8')
    return d
 def test_demo(self):
    self.assertEqual((len(self.cards),self.report['files'],self.report['contact'],self.report['query']),(15,5,4,2))
    self.assertEqual(self.cards,k.load_index(self.out))
    self.assertNotIn('DEMO-SAMPLE-050',self.out.read_text(encoding='utf-8'))
    self.assertTrue(all(c['db']=='demo_catalog' for c in self.cards if c.get('sql')))
    self.assertTrue(all(c['id'] not in c['related'] for c in self.cards))
    self.assertTrue(all(c['tickets'] for c in self.cards))
    self.assertEqual({c['date'] for c in self.cards if c.get('name')=='Mei Lin'},{'2025-06-05'})
 def test_legacy_index(self):
    raw=self.out.read_text(encoding='utf-8').replace(k.INDEX_FORMAT,'')
    old=self.dir/'old.html'
    old.write_text(raw,encoding='utf-8')
    with self.assertRaisesRegex(ValueError,'current CaseRelay index'):k.load_index(old)
    self.run_cli('build',self.source,self.dir/'refreshed.html','--extend',old,fail=True)
 def test_unapproved_format(self):
    d=self.ticket('Root cause: ignored.',fn='ignore.dat')
    with self.assertRaisesRegex(ValueError,'No supported sources'):k.compile_cards(d)
    with self.assertRaises(ValueError):list(k.candidates(d/'ignore.dat'))
    with self.assertRaises(ValueError):k.excerpt(d/'ignore.dat','file',1,1)
 def test_contact(self):
    for q,name in [('Who handles ERP cost?','Mei Lin'),('谁负责ERP成本','Mei Lin'),('PIM pricer','Alex Tan'),('CRM 系统负责人','王伟')]:
        with self.subTest(q=q):
            self.assertEqual(k.search(self.cards,q)[0]['name'],name)
    for q in ['SCM cost owner','ERP pricer','unknownZZZ']:
        self.assertEqual(k.search(self.cards,q),[])
 def test_review(self):
    r=self.run_cli('review',self.out,'The component arrived after the morning release cutoff.')
    self.assertEqual(r['outcome'],'duplicate wording')
    self.assertTrue(r['suggested_section'])
    self.assertEqual(self.run_cli('review',self.out,'unknownZZZ')['candidates'],[])
 def test_annotation(self):
    f=k.REF/'review-example.csv'
    self.assertEqual(k.compile_cards(self.source,f)[1]['note'],10)
    broken=self.dir/'bad.csv'
    broken.write_text(f.read_text(encoding='utf-8').replace('import time','This is missing'))
    with self.assertRaisesRegex(ValueError,'Evidence changed'): k.compile_cards(self.source,broken)
 def test_update(self):
    batch=self.ticket('Mei Lin is no longer the ERP cost owner for MY.')
    new=self.dir/'new.html'
    report=self.run_cli('build',batch,new,'--extend',self.out)
    self.assertEqual(report['merged_totals']['contact'],5)
    matches=[c for c in k.load_index(new) if c.get('name')=='Mei Lin']
    self.assertEqual(len(matches),2)
    self.assertTrue(all('withdrawal' in c['warning'] for c in matches))
    self.assertEqual(len(k.load_index(self.out)),15)
    self.run_cli('build',batch,new,'--extend',new,'--replace',fail=True)
    self.assertEqual(self.run_cli('build',batch,self.dir/'again.html','--extend',new)['merged_totals']['contact'],5)
 def test_conflict(self):
    batch=self.ticket('MY ERP cost owner: Katy Lee')
    new=self.dir/'new.html'
    self.run_cli('build',batch,new,'--extend',self.out)
    names=[c for c in k.load_index(new) if c.get('role')=='cost']
    self.assertEqual(len(names),2)
    self.assertTrue(all('Multiple names' in c['warning'] for c in names))
 def test_duplicates(self):
    d=self.ticket('Root cause: missed cutoff.')
    shutil.copy(d/'OPS-180.txt',d/'OPS-180-copy.txt')
    self.assertEqual(k.compile_cards(d)[1]['duplicates'],1)
    self.ticket('Root cause: missed cutoff.',fn='OPS-181.txt')
    self.assertEqual(len(k.compile_cards(d)[0]),2)
    self.ticket('Root cause: different cause.',fn='OPS-180-revision.txt')
    self.assertEqual(len(k.compile_cards(d)[0]),3)
 def test_escape(self):
    d=self.ticket('Root cause: </script><strong>bad</strong>\nVerification: password = unsafe-value')
    out=self.dir/'safe.html'
    k.write_index(k.compile_cards(d)[0],out,False)
    self.assertNotIn('</script><strong>',out.read_text(encoding="utf-8"))
    self.assertNotIn('unsafe-value',out.read_text(encoding="utf-8"))
    self.assertIn('<strong>bad</strong>',str(k.load_index(out)))
    with self.assertRaises(ValueError):k.write_index(self.cards,out,False)
 def test_prose(self):
    d=self.ticket('We have confirmed that a release was delayed.\nPlease contact Mei Lin for ERP cost in MY.\nCheck the relevant ticket.')
    self.assertEqual([r['line'] for r in k.candidates(d/'OPS-180.txt')],[1,2])
    self.assertTrue('confirmed' in k.excerpt(d/'OPS-180.txt','file',1,1)['1'])
    self.assertEqual(k.compile_cards(d)[1]['contact'],1)
    self.assertEqual(self.run_cli('candidates',d/'OPS-180.txt')['total'],2)
    self.assertTrue('confirmed' in self.run_cli('excerpt',d/'OPS-180.txt','file','1','--count','1')['1'])
 def test_select(self):
    hit=self.run_cli('search',self.out,'workshop.component_cost SQL')
    self.assertEqual(len([c for c in hit if c.get('sql')]),2)
    self.assertTrue(all('workshop.component_cost' in c['tables'] for c in hit))
 def test_same_source(self):
    d=self.ticket('Verification: Another file.',fn='OPS-104-cost.txt')
    self.assertIn('Source name reused',self.run_cli('build',d,self.dir/'new.html','--extend',self.out,fail=True))

if __name__=='__main__':unittest.main()
