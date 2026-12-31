"""Ticket label rules are transparent local advice and never trigger a Jira write."""
from pathlib import Path
import json
import tempfile
import unittest
import contextlib
import io
from unittest.mock import patch
import caserelay

import desk
import tagging


class Tags(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.config={'topics':False,'rules':[
            dict(name='sales-portal',group='system',any=['WEB-1','销售门户']),
            dict(name='partner-portal',group='system',any=['WEB-2']),
            dict(name='sales-ap',group='group',all=['Sales'],any=['APAC','MY','SG']),
            dict(name='rollup',all=['parent price'],**{'except':['test only']})]}

    def names(self,title,existing=None):
        case=dict(title=title,jira_labels=existing or [],status='open')
        return [r['name'] for r in tagging.classify(case,self.config)]

    def test_require_explicit_scope_and_ignore_ambiguous_channels(self):
        self.assertEqual(self.names('WEB-1 · Sales · MY'),['sales-portal','sales-ap'])
        self.assertEqual(self.names('WEB-1 or WEB-2'),[])
        self.assertEqual(self.names('WEB-10'),[])
        self.assertEqual(self.names('销售门户'),['sales-portal'])
        self.assertEqual(self.names('Sales'),[])
        self.assertEqual(self.names('parent price, test only'),[])
        self.assertEqual(self.names('WEB-1',['partner-portal']),[])
        self.assertEqual(self.names('WEB-1',['sales-portal']),[])
        self.assertEqual(self.names('not WEB-1'),[])

    def test_explicit_negative_condition_can_be_a_rule(self):
        self.config['rules'].append(dict(name='late',any=['not delivered to ERP']))
        self.assertEqual(self.names('Cost not delivered to ERP'),['late'])

    def test_rehearsal_tags_come_from_current_ticket_only(self):
        desk.rehearsal(self.home,True)
        app=desk.Desk(self.home,True,True)
        state=app.call('ask',dict(key='OPS-143',text='show labels'))
        self.assertIn('quote-support',state['answer'])
        self.assertIn('bundled-cost',state['answer'])
        self.assertIn('L8',state['answer'])
        self.assertNotIn('bundled-cost',app.call('ask',dict(key='OPS-144',text='标签'))['answer'])
        with self.assertRaises(ValueError):
            app.call('set_labels',dict(key='OPS-144'))
        self.assertIn('missing-cost',app.call('ask',dict(key='OPS-144',text='labels'))['answer'])

    def test_custom_policy_only_applies_locally(self):
        path=self.home/'labels.json'
        self.assertTrue(tagging.policy(self.home)['topics'])
        path.write_text(json.dumps(self.config),encoding='utf8')
        self.assertEqual(tagging.policy(self.home),self.config)
        for bad in ({'rules':{}},{'rules':[{'anything':'unknown'}]},
                    {'rules':[dict(name='bad name',all=['ok'])]}, {'rules':[],'topics':1}):
            path.write_text(json.dumps(bad),encoding='utf8')
            with self.assertRaises(ValueError):
                tagging.policy(self.home)

    def test_authorized_profile_can_opt_into_comments_without_a_network_call(self):
        with patch('builtins.input',side_effect=['demo','cloud','12345678-aaaa-4000-9000-bbbbbbbbbbbb',
                                                 'OPS','30','']), contextlib.redirect_stdout(io.StringIO()):
            caserelay.setup(self.home,True)
        cfg=json.loads((self.home/'config.json').read_text())
        self.assertTrue(cfg['jira']['include_comments'])
        caserelay.check(cfg)
