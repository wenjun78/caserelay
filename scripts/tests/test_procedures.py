"""The general library has a different source and lifecycle from Jira notes."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desk
import discovery
import procedures
import relay_core
from test_sync import jira, settings
from test_jira_read import issue


class Procedures(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home/'desk.json').write_text(json.dumps(dict(reviewers=['Taylor'])),encoding='utf-8')
        self.r = desk.Desk(self.home, senior=True)
        self.r.actor = 'Taylor'
        self.a = desk.Desk(self.home)
        self.a.actor = 'Jamie'
        self.profile = settings()
        relay_core.sync(self.profile,self.home,jira(issue()))
        self.note = dict(title='Missing component cost', scope='MY ERP',
                         check='Compare the parent price with the component list.',
                         exception='Ask for separate pricing only after ruling out a bundle.',
                         reference='Pricing handbook section 4',owner='Pricing team',
                         expires=(procedures.today()+timedelta(days=5)).isoformat(),
                         reason='Verified against procedure.', independent=True)

    def items(self, reviewer=False):
        return (self.r if reviewer else self.a).call('state',{})['procedures']

    def decide(self, action, **extra):
        row, = self.items(True)
        payload = dict(id=row['id'],rev=row['rev'],reason='Verified the procedure.',confirmed=True)
        payload.update(extra)
        return self.r.call('procedure_'+action,payload)

    def publish(self):
        self.r.call('procedure_save', self.note)
        self.decide('approve')
        self.decide('apply')

    def test_permission_and_confirmation(self):
        for op in procedures.ACTIONS:
            with self.assertRaises(ValueError):
                self.a.call(op,self.note)
        self.r.call('procedure_save',self.note)
        self.assertFalse(self.items())
        for action in ('apply','retire'):
            with self.assertRaises(ValueError):
                self.decide(action)
        with self.assertRaises(ValueError):
            self.decide('approve',confirmed=False)
        self.decide('approve')
        self.assertFalse(self.items())
        self.decide('apply')
        self.assertEqual(self.items()[0]['page']['reference'],self.note['reference'])

    def test_no_automatic_promotion_or_unsafe_fields(self):
        self.assertFalse(self.items(True))
        for field, value in [('independent',False),('title','按OPS-143原文'),
                             ('reason','Please read ＯＰＳ－１５９'), ('check','https://example.invalid'),
                             ('reference','copied from JIRA-42'), ('expires','20340112'),
                             ('expires',procedures.today().strftime('%Y%m%d')),
                             ('expires',procedures.today().isoformat()),('owner','p@example.invalid')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.r.call('procedure_save',{**self.note,field:value})
        self.assertFalse(self.items(True))

    def test_retention_does_not_depend_on_jira(self):
        self.publish()
        before = self.items()
        relay_core.sync(self.profile,self.home,jira())
        self.assertEqual(self.items(),before)
        self.assertFalse(self.a.call('state',{})['tickets'])
        self.assertTrue(self.a.call('ask_all',dict(text='missing component'))['results'])
        with patch('procedures.today',return_value=procedures.today()+timedelta(days=5)):
            self.assertFalse(self.items())
            self.assertTrue(self.items(True)[0]['expired'])
            self.assertFalse(self.a.call('ask_all',dict(text='component'))['results'])

    def test_old_version_is_kept_until_human_apply(self):
        self.publish()
        old = self.items()
        self.decide('save',**{**self.note,'title':'Verify the warranty'})
        self.assertEqual(self.items(),old)
        self.decide('approve')
        first = self.items(True)[0]['rev']
        self.decide('save',**{**self.note,'title':'Check the inclusion date'})
        for v in (first,self.items(True)[0]['rev']):
            with self.assertRaises(ValueError):
                self.decide('apply',rev=v)
        self.decide('discard')
        self.assertEqual(self.items(),old)
        self.decide('retire')
        self.assertFalse(self.items(True))
        self.publish()
        self.assertGreater(self.items()[0]['id'],old[0]['id'])

    def test_only_unambiguous_matches_are_suggested(self):
        self.publish()
        rows = self.items()
        self.assertTrue(discovery.procedure_matches(rows,'MY ERP missing component cost',automatic=True))
        for q in ('SG ERP missing component cost','ERP missing component cost','MY ERP account',
                  'SG and MY ERP missing component cost'):
            self.assertFalse(discovery.procedure_matches(rows,q,automatic=True),q)

    def test_lightweight_updates_never_send_translation_requests(self):
        initial = self.a.call('state',{})
        with patch.object(desk.localize,'render',side_effect=AssertionError):
            self.assertEqual(self.a.call('pulse',{}),dict(marker=initial['marker']))
        self.publish()
        self.assertNotEqual(self.a.call('pulse',{})['marker'],initial['marker'])
