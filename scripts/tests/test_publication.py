"""Publication visibility, independent identity and counterexamples on a complete refresh."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import learning
import relay_core
from test_jira_read import issue
from test_learning import closed
from test_sync import jira, settings


KEY = 'OPS-801'
RULE = 'Instruction: Always wait for the carrier label service when orders are stuck.'
FIX = 'Instruction: Check the carrier service status and stock count before taking action.'


def warehouse(key=KEY, cause='The carrier label service was down.', scope='MY WMS'):
    return closed(key, summary=scope+' orders stuck in the shipping queue',
                  description=f'Scope: {scope}\nSymptom: Orders stayed in the shipping queue.\n'
                              f'Root cause: {cause}\nVerification: Checked the service status page.')


def exception(key='OPS-802', scope='MY WMS'):
    return warehouse(key, 'A stock count held the warehouse lock.', scope)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.sync(warehouse())

    def sync(self, *tickets):
        return relay_core.sync(settings(), self.home, jira(*tickets))

    def state(self, reviewer=True, **args):
        return learning.dispatch(self.home, 'editor' if reviewer else 'analyst', reviewer, 'state', args)

    def draft(self, key=KEY):
        return next(d for d in self.state()['drafts'] if d['key'] == key)

    def act(self, action, key=KEY, **args):
        params = dict(key=key, rev=self.draft(key)['rev'], reason='Checked the current evidence.')
        return learning.dispatch(self.home, 'editor', True, action, dict(params, **args))

    def apply(self, key=KEY):
        self.act('approve', key)
        result = self.act('apply', key)
        return next(p for p in result['wiki'] if p['key'] == key)

    def publish_rule(self):
        self.act('edit', text=self.draft()['text']+'\n'+RULE)
        return self.apply()

    def report(self, version):
        return learning.dispatch(self.home, 'analyst', False, 'submit_item',
                                 dict(category='article', key=KEY, version=version,
                                      text='Does this apply during stock counts?'))['submissions'][0]

    def test_reopen_purges_and_never_reuses_a_citation(self):
        first = self.publish_rule()
        submitted = self.report(first['version'])
        self.assertEqual(submitted['version'], first['version'])
        self.sync(issue(KEY))
        self.assertEqual(self.state(False)['wiki'], [])
        stale, = self.state()['submissions']
        self.assertEqual(stale['archived_version'], first['version'])
        self.assertNotIn('version', stale)
        with learning.transaction(self.home) as db:
            for table in ('editions', 'draft_revisions', 'cases'):
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone(), (0,))
        self.sync(warehouse())
        self.act('edit', text=self.draft()['text']+'\n'+FIX)
        new = self.apply()
        self.assertGreater(new['version'], first['version'])
        self.assertNotEqual(new['edition_id'], first['edition_id'])
        self.assertNotIn('version', self.state(False)['submissions'][0])
        self.assertEqual(self.draft()['revisions'][-1]['edition_id'], new['edition_id'])
        with self.assertRaisesRegex(ValueError, 'cited wiki page changed'):
            self.report(first['version'])
        self.act('reopen')
        with self.assertRaisesRegex(ValueError, 'Feedback changed'):
            self.act('model_edit', text=self.draft()['text']+'\nInstruction: Check the cutoff.',
                     origin=dict(id=stale['id'], rev=stale['rev']))

    def test_withdrawn_and_returning_source_do_not_require_a_key_tombstone(self):
        old = self.apply()
        self.report(old['version'])
        self.sync()
        self.assertEqual(self.state()['submissions'], [])
        with learning.transaction(self.home) as db:
            self.assertNotIn(KEY, ' '.join(db.iterdump()))
        self.sync(warehouse())
        self.assertGreater(self.apply()['version'], old['version'])

    def test_migration_reserves_withdrawn_versions_and_expires_legacy_reports(self):
        page = self.apply()
        self.report(page['version'])
        with learning.transaction(self.home, True) as db:
            # Emulate an earlier database whose report only stored key and version.
            db.execute('DROP TABLE publication_clock')
            item = json.loads(db.execute('SELECT body FROM user_feedback').fetchone()[0])
            del item['edition_id']
            db.execute('UPDATE user_feedback SET body=?', (learning.dump(item),))
        self.assertEqual(self.state()['submissions'][0]['archived_version'], page['version'])
        self.sync(issue(KEY))
        self.sync(warehouse())
        self.assertGreater(self.apply()['version'], page['version'])

    def test_interleaved_publications_have_consistent_history_and_revision_numbers(self):
        self.sync(warehouse(), closed())
        one = self.apply()
        two = self.apply('OPS-125')
        self.act('reopen')
        self.act('edit', text=self.draft()['text']+'\n'+FIX)
        three = self.apply()
        self.assertEqual([p['version'] for p in (one, two, three)], [1, 2, 3])
        self.assertEqual([r['version'] for r in self.draft()['revisions'] if 'version' in r], [1, 3])
        history = learning.dispatch(self.home, 'editor', True, 'history', dict(key=KEY))
        self.assertEqual(history, [three, one])
        with learning.transaction(self.home, True) as db:
            db.execute('DROP TABLE draft_revisions')
        self.assertEqual([r['version'] for r in self.draft()['revisions']], [1, 3])

    def test_applied_rule_is_held_with_live_evidence_until_corrected_and_applied(self):
        page = self.publish_rule()
        self.sync(warehouse(), exception())
        d = self.draft()
        self.assertEqual((d['status'], d['suspended'], d['before']), ('held', True, page['text']))
        self.assertEqual(d['challenges'][0]['key'], 'OPS-802')
        self.assertIn('stock count', d['challenges'][0]['reason'])
        self.assertIn('OPS-802', str(d['issues']))
        self.assertFalse(self.state(False)['wiki'])
        self.assertNotIn('challenges', self.state(False))
        self.assertIn('suspended', [e['event'] for e in self.state()['log']])
        with self.assertRaises(ValueError):
            self.act('approve')
        self.act('edit', text=d['text'].replace(RULE, FIX))
        self.act('approve')
        self.assertFalse(self.state(False)['wiki'])
        self.act('apply')
        self.assertIn(FIX, self.state(False)['wiki'][0]['text'])
        self.assertFalse(self.draft()['suspended'] or self.draft()['challenges'])

    def test_withdrawn_counterexample_clears_details_without_auto_reinstatement(self):
        self.publish_rule()
        self.sync(warehouse(), exception())
        with patch('learning.challenges', side_effect=AssertionError('Unchanged snapshot rechecked')):
            self.sync(warehouse(), exception())
        self.sync(warehouse())
        d = self.draft()
        self.assertEqual((d['status'], d['suspended'], d['challenges']), ('pending', True, []))
        self.assertNotIn('OPS-802', str(self.state()))
        self.assertFalse(self.state(False)['wiki'])
        self.apply()
        self.assertIn(RULE, self.state(False)['wiki'][0]['text'])

    def test_in_progress_replacement_survives_suspension_and_needs_fresh_approval(self):
        self.publish_rule()
        self.act('reopen')
        revised = self.draft()['text'].replace(RULE, FIX)
        self.act('edit', text=revised)
        self.act('approve')
        rev = self.draft()['rev']
        self.sync(warehouse(), exception())
        d = self.draft()
        self.assertEqual((d['status'], d['text'], d['suspended']), ('pending', revised, True))
        self.assertFalse(self.state(False)['wiki'])
        with self.assertRaisesRegex(ValueError, 'newer version'):
            self.act('apply', rev=rev)
        with self.assertRaises(ValueError):
            self.act('apply')
        self.apply()

    def test_rejection_and_withdrawal_never_republish_an_unsafe_rule(self):
        self.publish_rule()
        self.sync(warehouse(), exception())
        self.act('reject')
        self.sync(warehouse())
        self.assertEqual(self.draft()['status'], 'rejected')
        self.assertNotIn('OPS-802', str(self.state()))
        self.assertFalse(self.state(False)['wiki'])

    def test_different_scope_and_non_universal_checks_stay_active(self):
        page = self.publish_rule()
        self.sync(warehouse(), exception(scope='SG WMS'), exception('OPS-804', 'MY CRM'))
        self.assertEqual(self.state(False)['wiki'], [page])
        self.act('reopen')
        self.act('edit', text=self.draft()['text'].replace(RULE, FIX))
        revised = self.apply()
        self.sync(warehouse(), exception())
        self.assertEqual(self.state(False)['wiki'], [revised])

    def test_repeated_cases_cannot_crowd_out_a_distinct_challenge(self):
        self.publish_rule()
        cases = [warehouse(f'OPS-{i}') for i in range(840, 882)]
        self.sync(warehouse(), *cases, exception())
        self.assertFalse(self.state(False)['wiki'])
        self.assertEqual(self.draft()['challenges'][0]['key'], 'OPS-802')

    def test_failed_index_publication_rolls_back_challenge_and_eligibility_digest(self):
        page = self.publish_rule()
        with patch('knowledge.write_index', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.sync(warehouse(), exception())
        self.assertEqual(self.state(False)['wiki'], [page])
        self.sync(warehouse(), exception())
        self.assertFalse(self.state(False)['wiki'])
