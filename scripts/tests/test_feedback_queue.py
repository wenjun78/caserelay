"""Run an analyst, a second analyst and a reviewer against one temporary profile."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desk
import learning
import relay_core
from test_learning import closed
from test_sync import settings, jira
from test_jira_read import issue


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.policy = self.home/'desk.json'
        self.policy.write_text('{"reviewers":["reviewer"]}',encoding='utf-8')
        self.analyst, self.other, self.reviewer = [desk.Desk(self.home, role == 'reviewer')
                                                   for role in ('analyst','other','reviewer')]
        self.analyst.actor, self.other.actor, self.reviewer.actor = 'analyst','other','reviewer'
        self.sync(issue('OPS-144'),closed())

    def sync(self,*tickets):
        relay_core.sync(settings(), self.home, jira(*tickets))

    def submit(self,**params):
        return self.analyst.call('submit_item',dict({'key':'OPS-125','category':'answer',
                                                  'text':'The source link needs a scope check.'}, **params))

    def review(self):
        return self.reviewer.call('state',{})

    def test_feedback_has_no_wiki_authority(self):
        before = self.review()
        result = self.submit()
        self.assertFalse(result['drafts'] or result['log'] or result['wiki'])
        self.assertNotIn('suggestion',result['submissions'][0])
        self.assertFalse(self.other.call('state',{})['submissions'])
        self.assertFalse(self.other.call('ask',dict(key='OPS-144',text='Next?'))['submissions'])
        after = self.review()
        self.assertEqual(after['drafts'],before['drafts'])
        f, = after['submissions']
        self.assertEqual(f['actor'],'analyst')
        self.assertEqual(f['engine'],'checklist')
        self.assertIn('source ticket',f['suggestion'])
        for action in ('respond_item','approve','preview_edit','model_edit','apply','assign'):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.analyst.call(action,dict(key=f['key'],rev=f['rev'],id=f['id'],status='done',reason='Checked'))
        self.assertFalse(self.review()['wiki'])

    def test_status_response_persists_and_stale_replies_fail(self):
        f=self.submit(key='',category='idea')['submissions'][0]
        for status in ('planned','declined','new','done'):
            p=dict(id=f['id'],rev=f['rev'],status=status,reason='Checked the workflow.')
            state=self.reviewer.call('respond_item',p)
            with self.assertRaises(ValueError):
                self.reviewer.call('respond_item',p)
            f,=self.analyst.call('state',{})['submissions']
            self.assertEqual(f['status'],status)
            self.assertEqual(f['replies'][-1]['text'],p['reason'])
            self.assertNotIn('Checked the workflow.',str(state['log']))
        self.assertEqual(len(f['replies']),4)
        self.assertFalse(self.other.call('state',{})['submissions'])

    def test_invalid_context_and_redaction(self):
        for case in (dict(key='OPS-555'),dict(text=''),dict(category='approve'),
                     dict(text='a'*1501),dict(text='password: example'),dict(as_of='old'),
                     dict(text='somebody@example.invalid'),dict(version=42)):
            with self.subTest(case=case),self.assertRaises(ValueError):
                self.submit(**case)
        self.assertFalse(self.review()['submissions'])

    def test_withdrawn_sources_and_linked_feedback_are_removed(self):
        self.submit(key='OPS-144')
        self.submit(text='Compare OPS-144 before publishing.')
        self.submit(key='',text='Please simplify the navigation.',category='idea')
        self.sync(closed())
        item,=self.review()['submissions']
        self.assertEqual(item['category'],'idea')
        self.sync(issue('OPS-144'),closed())
        self.assertEqual(len(self.review()['submissions']),1)

    def test_declined_feedback_invalidates_a_model_preview(self):
        f=self.submit()['submissions'][0]
        d=self.review()['drafts'][0]
        self.policy.write_text(json.dumps({'reviewers':['reviewer'],'assistant':{'port':8080,'model':'test'}}))
        p=dict(id=f['id'],item_rev=f['rev'],key=d['key'],rev=d['rev'])
        with patch.object(desk.assistant_model,'suggest',return_value=dict(text='Check.',revision=d['text']+'\nInstruction: Test.')):
            result=self.reviewer.call('preview_edit',p)
        self.reviewer.call('respond_item',dict(id=f['id'],rev=f['rev'],status='declined',reason='No evidence.'))
        with self.assertRaisesRegex(ValueError,'Feedback changed'):
            self.reviewer.call('model_edit',dict(p,token=result['preview']['token']))
        self.assertEqual(self.review()['drafts'][0],d)

    def test_direct_prompt_preview_bound_to_one_revision_and_one_session(self):
        self.policy.write_text(json.dumps({'reviewers':['reviewer'],'assistant':{'port':8080,'model':'test'}}))
        d=self.review()['drafts'][0]
        p=dict(key=d['key'],rev=d['rev'],text='Add a date check.')
        predicted=d['text']+'\nInstruction: Compare release dates.'
        with patch.object(desk.assistant_model,'revise',return_value=predicted):
            state=self.reviewer.call('preview_edit',p)
        self.assertEqual(state['drafts'][0],d)
        cmd=dict(key=d['key'],rev=d['rev'],token=state['preview']['token'],text='Replace the evidence')
        state=self.reviewer.call('model_edit',cmd)
        self.assertEqual(state['drafts'][0]['text'],predicted)
        self.assertEqual(state['drafts'][0]['messages'][-2]['text'],p['text'])
        self.assertFalse(state['wiki'])
        with self.assertRaises(ValueError):
            self.reviewer.call('model_edit',cmd)

    def test_wiki_citations_require_publication_and_expire_on_reopen(self):
        q=dict(text='What does OPS-125 recommend?')
        for action in ('approve','apply'):
            self.assertEqual(self.analyst.call('ask_wiki',q)['sources'],[])
            d=self.review()['drafts'][0]
            self.reviewer.call(action,dict(key=d['key'],rev=d['rev'],reason='Confirmed evidence.'))
        result=self.analyst.call('ask_wiki',q)
        self.assertEqual(result['sources'],[dict(key='OPS-125',kind='wiki',version=1)])
        self.submit(version=1)
        self.sync(issue('OPS-125'))
        self.assertFalse(self.analyst.call('ask_wiki',q)['sources'])

    def test_assignee_changes_flow_only_from_the_next_sync(self):
        self.sync(issue('OPS-144',assignee=None))
        self.assertTrue(self.analyst.call('state',{})['tickets'][0]['unassigned'])
        with self.assertRaises(ValueError):
            self.analyst.call('assign',dict(key='OPS-144',name='Mei Lin'))
        self.sync(issue('OPS-144',assignee={'accountId':'id-5','displayName':'Mei Lin'}))
        t=self.analyst.call('state',{})['tickets'][0]
        self.assertEqual(t['assignee'],'Mei Lin')
        self.assertFalse(t.get('unassigned'))

    def test_explicit_wiki_source_request_and_line_lookup(self):
        self.home=self.home/'rehearsal'
        self.home.mkdir()
        self.analyst=desk.Desk(self.home)
        self.reviewer=desk.Desk(self.home,True,True)
        desk.rehearsal(self.home,True)
        for action in ('approve','apply'):
            d=next(d for d in self.review()['drafts'] if d['key']=='OPS-143')
            self.reviewer.call(action,dict(key=d['key'],rev=d['rev'],reason='Confirmed evidence.'))
        for question in ('Show me the wiki source','查看已审核知识库原文'):
            result=self.analyst.call('ask',dict(key='OPS-144',text=question))
            self.assertIn(dict(key='OPS-143',kind='wiki',version=1),result['sources'])
        result=self.analyst.call('ask',dict(key='OPS-144',text='Show the source of OPS-143'))
        self.assertEqual(result['sources'][0]['key'],'OPS-143')
        self.assertIn('line',result['sources'][0])
