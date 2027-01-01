"""Draft comparisons follow the scope and atomicity of the private case wiki."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import learning
import relay_core
from test_learning import closed
from test_sync import settings, jira


KEY='OPS-125'


class DraftHistory(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.cfg=settings()
        self.sync(closed())

    def sync(self,*cases):
        return relay_core.sync(self.cfg,self.home,jira(*cases))

    def draft(self):
        state=learning.dispatch(self.home,'reviewer',True)
        return next(d for d in state['drafts'] if d['key']==KEY)

    def act(self,action,text='',rev=None):
        automated=action.startswith('agent_')
        payload=dict(key=KEY,reason='Inspected the evidence.',text=text,
                     rev=self.draft()['rev'] if rev is None else rev)
        learning.dispatch(self.home,'helper' if automated else 'reviewer',not automated,
                          action,payload,agent=automated)
        return self.draft()

    def test_reviewer_can_trace_every_method_and_exact_before_and_after(self):
        a=self.draft()
        b=self.act('revise','Add instruction: Verify the release manifest.')
        c=self.act('edit',b['text'].replace('release manifest','configuration date'))
        d=self.act('agent_revision',c['text']+'\nException: Check the BOM.')
        e=self.act('model_edit',d['text'].replace('Check the BOM','Compare the parent cost'))
        versions=e['revisions']
        self.assertEqual([v['method'] for v in versions],
                         ['drafted','revise','edit','agent_revision','model_edit'])
        self.assertEqual([v['actor'] for v in versions],['CaseRelay','reviewer','reviewer','helper','reviewer'])
        self.assertTrue(all(v['at'] for v in versions))
        self.assertEqual([(v['rev'],v['text']) for v in versions],
                         [(x['rev'],x['text']) for x in (a,b,c,d,e)])
        self.sync(closed())
        self.assertEqual(self.draft()['revisions'],versions)
        self.assertFalse(learning.dispatch(self.home,'analyst',False)['wiki'])

    def test_unchanged_text_discussion_and_approval_do_not_duplicate_drafts(self):
        draft=self.draft()
        for action,text in [('edit',draft['text']),('feedback','What evidence supports this?'),
                            ('agent_reply','See the recorded cause.'),('approve','')]:
            self.assertEqual(self.act(action,text)['revisions'],draft['revisions'])
        published=self.act('apply')['revisions'][-1]
        self.assertEqual((published['method'],published['version'],published['text']),
                         ('apply',1,draft['text']))
        self.assertEqual(self.act('reopen')['revisions'][-1]['method'],'reopen')
        self.act('edit',draft['text']+'\nInstruction: Verify the release manifest.')
        self.act('approve')
        applied=self.act('apply')
        self.assertEqual([e['version'] for e in applied['revisions'] if e['method']=='apply'],[1,2])

    def test_stale_or_failed_edit_never_creates_a_version(self):
        initial=self.draft()
        self.act('approve')
        with self.assertRaisesRegex(ValueError,'newer version'):
            self.act('model_edit','Outdated suggestion.',initial['rev'])
        with self.assertRaises(ValueError):
            self.act('edit','')
        with patch('learning.put',side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.act('edit',initial['text']+'\nInstruction: Compare totals.')
        self.assertEqual(self.draft()['status'],'approved')
        self.assertEqual(self.draft()['revisions'],initial['revisions'])

    def test_model_edit_withdraws_approval_and_cannot_apply(self):
        original=self.act('approve')
        newer=self.act('model_edit',original['text']+'\nInstruction: Review components.')
        self.assertEqual(newer['status'],'pending')
        self.assertEqual(newer['revisions'][-1]['method'],'model_edit')
        with self.assertRaises(ValueError):
            self.act('apply')
        held=self.act('model_edit','Scope: MY ERP')
        self.assertEqual(held['status'],'held')
        with self.assertRaises(ValueError):
            self.act('approve')
        self.assertFalse(learning.dispatch(self.home,'analyst',False)['wiki'])

    def test_prior_versions_stay_out_of_analyst_and_agent_views(self):
        text=self.draft()['text']
        self.act('edit',text+'\nInstruction: Retired check.')
        self.act('edit',text)
        self.act('approve')
        self.act('apply')
        for role in ('analyst','agent'):
            agent=role=='agent'
            for action in ('state','brief'):
                state=learning.dispatch(self.home,role,False,action,dict(key=KEY),agent=agent)
                self.assertNotIn('revisions',str(state))
            with self.assertRaises(ValueError):
                learning.dispatch(self.home,role,False,'model_edit',
                                  dict(key=KEY,text='test',rev=self.draft()['rev']),agent=agent)
        self.assertNotIn('Retired check',str(learning.dispatch(self.home,'analyst',False)))

    def test_updated_source_retains_versions_but_reopening_purges_all_text(self):
        initial=self.draft()
        self.act('edit',initial['text']+'\nInstruction: Retired check.')
        update=closed()
        update['fields']['description']+='\nException: Applies only to this configuration.'
        self.sync(update)
        self.assertEqual([r['method'] for r in self.draft()['revisions']],['drafted','edit','refresh'])
        update['fields']['status']={'statusCategory':{'key':'indeterminate'}}
        self.sync(update)
        with learning.transaction(self.home) as db:
            self.assertFalse(db.execute('SELECT * FROM draft_revisions WHERE key=?',(KEY,)).fetchall())
        self.sync(closed())
        self.assertEqual(len(self.draft()['revisions']),1)
        self.assertNotIn('Retired check',str(self.draft()))

    def test_withdrawn_secondary_source_removes_even_an_old_revision(self):
        other=closed('OPS-126',summary='Reconciled another configuration.')
        self.sync(closed(),other)
        original=self.draft()['text']
        self.act('edit',original+'\nException: See OPS-126.')
        self.act('edit',original)
        self.assertIn('OPS-126',str(self.draft()['revisions']))
        self.sync(closed())
        self.assertNotIn('OPS-126',str(self.draft()['revisions']))
        with learning.transaction(self.home) as db:
            self.assertNotIn('OPS-126',str(db.execute('SELECT * FROM draft_revisions').fetchall()))

    def test_legacy_profile_requires_no_write_to_read_and_migrates_on_edit(self):
        self.act('approve')
        edition=self.act('apply')
        self.act('reopen')
        pending=self.act('revise','Add instruction: Check date.')
        with learning.transaction(self.home,True) as db:
            db.execute('DROP TABLE draft_revisions')
        history=self.draft()['revisions']
        self.assertEqual([(r['method'],r['text']) for r in history],
                         [('apply',edition['text']),('legacy',pending['text'])])
        self.assertEqual(history[-1]['actor'],'')
        with learning.transaction(self.home) as db:
            self.assertFalse(learning.has_revisions(db))
        after=self.act('edit',pending['text'].replace('Check date','Check time'))
        self.assertEqual(after['revisions'][:-1],history)
        self.assertEqual(after['revisions'][-1]['method'],'edit')
