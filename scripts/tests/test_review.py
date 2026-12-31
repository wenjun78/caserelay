"""Exercise the human workflow using only temporary copies and fictional evidence."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import review as flow
import knowledge as kb


class Review(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.box = Path(temp.name)
        def example(name):
            return Path(shutil.copy(kb.REF/name, self.box))
        self.index = example('knowledge-demo.html')
        self.scoped = example('draft-scoped.txt')
        self.broad = example('draft-broad.txt')
        self.wiki = example('wiki-example.md')
        self.roots = [shutil.copytree(kb.REF/p,self.box/p) for p in ('knowledge-sample','knowledge-update')]
        self.dbfile = self.box/'review.db'
        flow.init(self.dbfile,self.index,self.wiki,self.roots,[])
        self.db = flow.connect(self.dbfile)
        self.addCleanup(self.db.close)

    def start(self):
        x = flow.submit(self.db,self.scoped)
        self.assertEqual(x['state'],'pending')
        return x['id']

    def choose(self, number, action):
        with patch.object(flow,'prompt',return_value='Reviewed the two fictional tickets.'):
            return flow.decide(self.db,number,action)['state']

    def test_gates_and_reuse(self):
        before = self.wiki.read_bytes()
        bad = flow.submit(self.db,self.broad)
        self.assertEqual(bad['state'],'hold')
        self.assertEqual(bad['diff'],'')
        self.assertEqual({e['existing']['line'] for e in bad['findings']['counterexamples']},{5,6})
        with self.assertRaises(ValueError):
            self.choose(bad['id'],'approve')
        good = flow.submit(self.db,self.scoped,bad['id'])
        num = good['id']
        self.assertEqual(flow.request(self.db,bad['id'])['state'],'superseded')
        self.assertEqual(good['state'],'pending')
        self.assertIn('+',good['diff'])
        with self.assertRaises(ValueError):
            self.choose(num,'apply')
        self.assertEqual(self.choose(num,'approve'),'approved')
        self.assertEqual(flow.page(self.db)['version'],0)
        self.assertEqual(self.choose(num,'apply'),'applied')
        self.assertEqual(flow.page(self.db)['version'],1)
        self.assertIn('excluding bundled cost',flow.page(self.db)['body'])
        self.assertEqual(self.wiki.read_bytes(),before)
        self.assertEqual(flow.page(self.db,0)['body'],self.wiki.read_text(encoding='utf-8'))
        self.assertIn('excluding bundled cost',flow.inspect(self.db,num)['diff'])
        self.assertTrue(kb.search(flow.approved_cards(flow.page(self.db)),'bundled cost'))
        self.assertEqual(flow.submit(self.db,self.scoped)['state'],'duplicate')
        with self.assertRaises(ValueError):
            self.choose(num,'apply')

    def test_decline_and_return(self):
        first = self.start()
        self.assertEqual(self.choose(first,'return'),'returned')
        follow = flow.submit(self.db,self.scoped,first)['id']
        self.assertEqual(self.choose(follow,'reject'),'rejected')
        for number in (first,follow):
            with self.assertRaises(ValueError):
                self.choose(number,'approve')
        self.assertEqual(flow.page(self.db)['version'],0)

    def test_approval_can_be_revoked(self):
        num = self.start()
        self.choose(num,'approve')
        self.choose(num,'reject')
        with self.assertRaises(ValueError):
            self.choose(num,'apply')

    def test_interactive_only(self):
        num = self.start()
        cmd=[sys.executable,'-X','utf8','-B',flow.__file__,'approve',str(self.dbfile),str(num)]
        p=subprocess.run(cmd,input='Confirmed\nAPPROVE 1\n',text=True,capture_output=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('interactive terminal',p.stderr)
        self.assertEqual(flow.request(self.db,num)['state'],'pending')

    def test_cancel_or_missing_reason(self):
        num=self.start()
        with redirect_stdout(io.StringIO()), patch.object(sys.stdin,'isatty',return_value=True), \
                patch.object(sys.stdout,'isatty',return_value=True):
            for answers in ([''],['Checked both',''],['Checked both','APPROVE 99']):
                with patch('builtins.input',side_effect=answers), self.assertRaises(ValueError):
                    flow.decide(self.db,num,'approve')
        self.assertEqual(flow.request(self.db,num)['state'],'pending')

    def test_confirmed_interactive_dialogue_on_fictional_copy(self):
        num=self.start()
        screen=io.StringIO()
        with redirect_stdout(screen), patch.object(sys.stdin,'isatty',return_value=True), \
                patch.object(sys.stdout,'isatty',return_value=True), patch('builtins.input',side_effect=[
                    'Checked both ticket examples',f'APPROVE {num}',
                    'Reviewed the exact local change',f'APPLY {num}']):
            self.assertEqual(flow.decide(self.db,num,'approve')['state'],'approved')
            self.assertEqual(flow.page(self.db)['version'],0)
            self.assertEqual(flow.decide(self.db,num,'apply')['state'],'applied')
        self.assertEqual(flow.page(self.db)['version'],1)
        self.assertIn('OPS-104-cost.txt:5',screen.getvalue())
        self.assertIn('OPS-125-cost.txt:6',screen.getvalue())
        self.assertIn('+++ proposed.md',screen.getvalue())

    def test_reviewer_role(self):
        num=self.start()
        with patch.object(flow,'account',return_value='unlisted-reviewer'), self.assertRaises(ValueError):
            self.choose(num,'approve')
        self.choose(num,'approve')
        with patch.object(flow,'account',return_value='unlisted-reviewer'), self.assertRaises(ValueError):
            self.choose(num,'apply')

    def test_decisions_have_daily_history(self):
        num=self.start()
        self.choose(num,'approve')
        self.choose(num,'apply')
        all_events=flow.history(self.db)
        day=all_events[-1]['at'][:10]
        self.assertEqual([e['event'] for e in all_events],['baseline','pending','approved','applied'])
        self.assertTrue(all(e['actor']==flow.account() for e in all_events))
        self.assertTrue(flow.history(self.db,day)[-1]['reason'])
        self.assertEqual(flow.history(self.db,'2001-01-01'),[])

    def test_concurrent_edits(self):
        a,b=self.start(),self.start()
        self.choose(a,'approve')
        self.choose(b,'approve')
        self.choose(a,'apply')
        self.assertEqual(flow.request(self.db,b)['state'],'stale')
        with self.assertRaises(ValueError):
            self.choose(b,'apply')

    def test_edit_while_reviewer_is_reading(self):
        num=self.start()
        def race(*_):
            self.scoped.write_text('Resolution: Changed while viewing.',encoding='utf-8')
            return 'Checked'
        with patch.object(flow,'prompt',side_effect=race):
            self.assertEqual(flow.decide(self.db,num,'approve')['state'],'stale')

    def test_change_after_approval(self):
        for item in (self.scoped,self.index,self.wiki,self.roots[1]/'OPS-125-cost.txt'):
            with self.subTest(item=item):
                before=item.read_bytes()
                num=self.start()
                self.choose(num,'approve')
                item.write_bytes(before+b'\nChanged after review.\n')
                self.assertEqual(self.choose(num,'apply'),'stale')
                item.write_bytes(before)
                with self.assertRaises(ValueError):
                    self.choose(num,'apply')
        self.assertEqual(flow.page(self.db)['version'],0)

    def test_lost_evidence(self):
        num = self.start()
        self.choose(num,'approve')
        (self.roots[0]/'OPS-104-cost.txt').unlink()
        self.assertEqual(self.choose(num,'apply'),'stale')

    def test_supersede_requires_fresh_consent(self):
        num=self.start()
        self.choose(num,'approve')
        new=flow.submit(self.db,self.scoped,num)
        self.assertEqual(new['state'],'pending')
        with self.assertRaises(ValueError):
            self.choose(num,'apply')

    def test_reviewer_conflict_during_prompt(self):
        num=self.start()
        def concurrent(*_):
            self.choose(num,'reject')
            return 'Confirmed'
        with patch.object(flow,'prompt',side_effect=concurrent), self.assertRaises(ValueError):
            flow.decide(self.db,num,'approve')
        self.assertEqual(flow.request(self.db,num)['state'],'rejected')

    def test_invalid_amendment_and_new_register(self):
        with self.assertRaises(ValueError):
            flow.submit(self.db,self.scoped,target=1)
        with self.assertRaises(FileExistsError):
            flow.init(self.dbfile,self.index,self.wiki,[],[])

    def test_replace_approved_rule(self):
        other = self.box/'other.db'
        self.wiki.write_text(self.wiki.read_text(encoding='utf-8')+'- Resolution: Ask the regional desk to check the quote.\n',encoding='utf-8')
        line = len(self.wiki.read_text(encoding='utf-8').splitlines())
        flow.init(other,self.index,self.wiki,self.roots,[])
        db=flow.connect(other)
        self.addCleanup(db.close)
        record=flow.submit(db,self.scoped,target=line)
        self.assertEqual(record['state'],'pending')
        self.assertIn('-- Resolution: Ask',record['diff'])
        with patch.object(flow,'prompt',return_value='Supersede old rule'):
            flow.decide(db,record['id'],'approve')
            flow.decide(db,record['id'],'apply')
        self.assertNotIn('regional desk',flow.page(db)['body'])
        self.assertIn('regional desk',flow.page(db,0)['body'])
        self.assertIn('Scope: MY ERP quotes',flow.page(db)['body'])
        self.assertIn('Verification: Confirm release inclusion',flow.page(db)['body'])

    def test_demo_and_cross_process(self):
        def cli(verb,*args):
            cmd=[sys.executable,'-X','utf8','-B',flow.__file__,verb,str(self.dbfile),*map(str,args)]
            done=subprocess.run(cmd,encoding='utf-8',capture_output=True)
            self.assertEqual(done.returncode,0,done.stderr)
            return json.loads(done.stdout)
        first=cli('submit',self.broad)
        self.assertEqual(cli('show',first['id'])['state'],'hold')
        second=cli('submit',self.scoped,'--revises',first['id'])
        self.assertEqual(cli('show',second['id'])['state'],'pending')
        self.assertEqual(cli('queue')[0]['id'],second['id'])
        self.assertEqual(cli('page')['version'],0)
        self.assertTrue(cli('search','morning release'))
        self.assertIn('actor',cli('history')[0])


    def test_source_unknown_in_text(self):
        self.scoped.write_text(self.scoped.read_text().replace('OPS-104','OPS-919').replace('OPS-125','OPS-991'))
        record=flow.submit(self.db,self.scoped)
        self.assertEqual(record['state'],'revise')
        self.assertFalse(record['diff'])
        self.assertIn('OPS-991',str(record['findings']['missing']))

    def test_queue_checks_status(self):
        num=self.start()
        self.choose(num,'approve')
        self.scoped.write_text('Reworded after the fact.')
        self.assertEqual(flow.queue(self.db)[0]['state'],'stale')

    def test_approved_owner(self):
        data = dict(version=3,body='# ERP\n- MY ERP cost owner: Katy Lee [OPS-125, 2025-06-12]\n')
        hits=kb.search(flow.approved_cards(data),'Who handles ERP cost?')
        self.assertEqual(hits[0]['name'],'Katy Lee')
        self.assertEqual(hits[0]['line'],2)

    def test_scope_mismatch_on_amendment(self):
        other = self.box/'elsewhere.db'
        self.wiki.write_text('# Canada only\n- Resolution: Contact the regional desk for quotes.\n')
        flow.init(other,self.index,self.wiki,self.roots,[])
        db=flow.connect(other)
        self.addCleanup(db.close)
        with self.assertRaisesRegex(ValueError,'scope'):
            flow.submit(db,self.scoped,target=2)

    def test_different_markets_are_not_the_same_rule(self):
        card=kb.card('note','ERP · Root cause','The MY ERP release cutoff is 09:00.',
                     'OPS-104.txt','file',1,'2025-06-01','ERP','MY',['OPS-104'],basis='reported')
        for market, conflict in [('MY',True),('SG',False)]:
            report=flow.editor.review([card], f'Title: {market} ERP release\nDate: 2025-06-19\n'
                f'Root cause: The {market} ERP release cutoff is 11:00.\nVerification: Confirm release log.',
                'OPS-143.txt')
            self.assertEqual(bool(report['contradictions']),conflict)
            if not conflict:
                self.assertTrue(report['scope_differences'])

    def test_reversed_source_and_wrong_line(self):
        folder=self.box/'reversal'
        folder.mkdir()
        f=folder/'OPS-301.txt'
        text='Root cause: For all missing component prices after the monthly release, billing a separate component cost is permitted.'
        f.write_text(text,encoding='utf-8')
        cards=kb.compile_cards(folder)[0]
        self.assertEqual(kb.locate(cards,'OPS-301.txt:1',folder)[0]['original']['status'],'verified')
        f.write_text(text.replace('permitted','prohibited'),encoding='utf-8')
        self.assertEqual(kb.locate(cards,'OPS-301.txt:1',folder)[0]['original']['status'],'differs')
        self.assertEqual(kb.locate(cards,'OPS-301.txt:999',folder),[])

    def test_large_day_net(self):
        batch=[kb.card('note','ERP · Symptom','Component cost missing.',f'OPS-{100+i}.txt','file',1)
               for i in range(201)]
        day='2025-06-19'
        first=kb.track([],[],batch,day,day+'T09:00:00Z','build')
        result=kb.daily(kb.track(batch,first,batch[:-1],day,day+'T10:00:00Z','rebuild'))[0]
        self.assertEqual(len(result['added'])+result['not_listed'].get('added',0),200)
        self.assertFalse(result['removed'])

if __name__ == '__main__':
    unittest.main()
