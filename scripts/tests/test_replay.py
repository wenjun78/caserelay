"""Fictional, offline regressions for before/after coverage and next checks."""
import copy
from pathlib import Path
import sqlite3
import tempfile
import unittest

import desk
import guide
import learning
import replay


SCOPE = 'MY WMS'
SYMPTOM = 'Orders stuck in the shipping queue.'
CARRIER = 'The carrier label service was down.'
INVENTORY = 'A stock count held the warehouse lock.'
STATUS = 'Check the carrier service status page.'
COUNT = 'Check whether a stock count is open.'


def case(key, cause=CARRIER, check=STATUS, *, scope=SCOPE, symptom=SYMPTOM, resolved=True):
    fields = [('Scope', scope), ('Symptom', symptom)]
    if resolved:
        fields += [('Root cause', cause), ('Verification', check)]
    return dict(key=key, status='resolved' if resolved else 'open', title=scope + ' ' + symptom,
                evidence=[dict(field=k, text=k + ': ' + v, line=i) for i, (k, v) in enumerate(fields, 1)],
                created='2026-03-01T00:00:00.000Z' if resolved else '2026-03-03T00:00:00.000Z',
                updated='2026-03-02T00:00:00.000Z' if resolved else '2026-03-04T00:00:00.000Z')


def article(check, *, cause=CARRIER, scope=SCOPE):
    return f'Scope: {scope}\nSymptom: {SYMPTOM}\nRoot cause: {cause}\nVerification: {check}'


def draft(key='OPS-1', check=STATUS, **kwargs):
    return dict(key=key, rev=5, text=article(check, **kwargs), before='', status='pending')


class Replay(unittest.TestCase):
    def setUp(self):
        self.source = case('OPS-1')
        self.a = case('OPS-2')
        self.b = case('OPS-3', INVENTORY, COUNT)
        self.tickets = [self.source, self.a, self.b]

    def test_added_and_removed_checks_are_independent(self):
        result = replay.compare(dict(draft(), before=article(COUNT)), self.tickets)
        self.assertEqual(result['counts'], dict(gained=1, lost=1, risk=0, unchanged=0, unknown=0))
        rows = {r['key']: r for r in result['rows']}
        self.assertEqual(rows['OPS-2']['before'], 'missing')
        self.assertEqual(rows['OPS-2']['after'], 'match')
        self.assertEqual(rows['OPS-3']['before'], 'match')
        self.assertEqual(rows['OPS-3']['after'], 'missing')
        self.assertEqual(result['observed'], 0)
        self.assertFalse(result['truncated'])

    def test_no_authoring_sources_cross_scope_or_open_tickets(self):
        cases = self.tickets + [case('WMS-3'), case('OPS-4', scope='SG WMS'),
                                case('OPS-5', scope='MY ERP'), case('OPS-6', scope='WMS'),
                                case('OPS-7', resolved=False), dict(case('OPS-8'), excluded_resolution=True),
                                case('OPS-9', symptom='Thermal printer pages are blank.')]
        record = dict(draft(), sources=['OPS-1', 'OPS-2'])
        self.assertEqual([r['key'] for r in replay.compare(record, cases)['rows']], ['OPS-3'])
        record['before'] = article(COUNT) + '\nException: See OPS-3 for the stock count.'
        self.assertEqual(replay.compare(record, cases)['total'], 0)
        self.assertEqual(replay.compare(draft(), cases[1:])['total'], 0)
        self.assertEqual(replay.compare(draft(scope='MY WMS exclude EU'), cases)['total'], 0)

    def test_broad_rule_and_negation_are_risks_even_with_a_matching_check(self):
        broad = draft()
        broad['text'] += '\nInstruction: Whenever orders are stuck in the shipping queue, restart the sync service.'
        result = replay.compare(broad, self.tickets)
        self.assertEqual(result['counts']['risk'], 2)
        contradiction = draft()
        contradiction['text'] += '\nInstruction: Do not check the carrier service status page.'
        result = replay.compare(contradiction, self.tickets[:2])
        self.assertEqual(result['counts']['risk'], 1)

    def test_multi_step_missing_or_another_language_is_unknown(self):
        multi = case('OPS-4')
        multi['evidence'].append(dict(field='Verification', text='Verification: ' + COUNT, line=90))
        unverified = [self.source, multi, case('OPS-5', check='TBD'), case('OPS-6', cause='unknown'),
                      case('OPS-7', check='核对发货记录。')]
        self.assertEqual(replay.compare(draft(), unverified)['counts']['unknown'], 4)

    def test_bounded_and_independent_of_summary_and_order(self):
        cases = [case('OPS-' + str(i)) for i in range(1, 55)]
        before = replay.compare(draft(), cases)
        for row in cases:
            row.update(summary='Closure for another project in SG.', handlers=['Alice'])
        after = replay.compare(draft(), list(reversed(cases)))
        self.assertEqual(before, after)
        self.assertTrue(before['truncated'])
        self.assertEqual(before['total'], 53)
        self.assertEqual(sum(before['counts'].values()), 40)
        self.assertNotIn('Alice', str(before))

    def test_observation_is_checked_without_preserving_opening_text(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        # An upgraded profile has no preceding observation.
        self.assertEqual(replay.compare(draft(), self.tickets, db)['observed'], 0)
        first = dict(self.a, status='open')
        replay.remember(db, [first])
        replay.remember(db, self.tickets)
        observed = replay.compare(draft(), self.tickets, db)
        self.assertEqual(observed['observed'], 1)
        self.assertEqual([r['key'] for r in observed['rows'] if r['observed']], ['OPS-2'])
        self.assertNotIn(SYMPTOM, str(db.execute('SELECT * FROM replay_intake').fetchall()))
        changed = dict(first, title=first['title'] + ' after repeated stalls')
        replay.remember(db, [self.source, dict(changed, status='resolved')])
        self.assertEqual(replay.compare(draft(), [self.source, dict(changed, status='resolved')], db)['observed'], 0)
        replay.remember(db, [self.source, changed])
        replay.remember(db, self.tickets)
        self.assertEqual(replay.compare(draft(), self.tickets, db)['observed'], 0)
        replay.remember(db, [self.source])
        self.assertEqual(db.execute('SELECT COUNT(*) FROM replay_intake').fetchone()[0], 0)

    def test_recurrence_groups_keep_check_variants_and_never_merge_outcomes(self):
        cases = [draft(), draft('OPS-2', COUNT), draft('WMS-2'), draft('OPS-3', scope='SG WMS'),
                 draft('OPS-4', cause='The carrier label service was not down.'),
                 dict(draft('OPS-5'), status='approved'), dict(draft('OPS-6'), status='applied'),
                 dict(draft('OPS-7'), status='rejected'),
                 dict(draft('OPS-8'), text=article(STATUS) + '\nException: Only after noon.')]
        old = copy.deepcopy(cases)
        self.assertEqual(replay.clusters(cases), [dict(keys=['OPS-1', 'OPS-2'], count=2,
                         scope=SCOPE, cause=CARRIER, check='', check_variants=2)])
        self.assertEqual(old, cases)
        self.assertEqual(replay.clusters([draft(), draft('OPS-2')])[0]['check'], STATUS)

    def test_question_prefers_check_with_balanced_coverage_across_distinct_causes(self):
        target = case('OPS-22', resolved=False)
        cases = [target, self.a, self.b, case('OPS-4', 'Stale carrier cache.', STATUS),
                 case('OPS-5', 'Wrong warehouse ID.', 'Confirm the warehouse ID.')]
        question = replay.next_question(target, guide.prepare(cases, []), {t['key']: t for t in cases})
        self.assertEqual(question['check'], STATUS)
        self.assertEqual(set(question['alternatives']), {'OPS-3', 'OPS-5'})
        self.assertIn('？', question['question_zh'])
        self.assertIsNone(replay.next_question(self.a, guide.prepare(cases, [])))

    def test_no_question_if_only_one_usable_check_or_unverified_scope(self):
        target = case('OPS-22', resolved=False)
        for other in (case('OPS-23', INVENTORY, STATUS), case('SVC-44', INVENTORY, COUNT),
                      case('OPS-4', INVENTORY, COUNT, scope='SG WMS'),
                      dict(self.b, updated=target['created']), case('OPS-5', INVENTORY, 'Delete the queue.'),
                      dict(self.b, excluded_resolution=True)):
            cases = [target, self.a, other]
            self.assertIsNone(replay.next_question(target, guide.prepare(cases, []), {t['key']: t for t in cases}))

    def test_only_reviewers_can_replay_the_saved_draft(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            desk.rehearsal(home)
            desk.rehearsal(home, resolved=True)
            payload = dict(replay_key='OPS-143')
            analyst = learning.dispatch(home, 'agent', False, payload=payload)
            self.assertNotIn('replay', analyst)
            self.assertNotIn('clusters', analyst)
            ticket = next(t for t in analyst['tickets'] if t['key'] == 'OPS-144')
            self.assertEqual(ticket['next_question']['key'], 'OPS-104')
            review = learning.dispatch(home, 'reviewer', True, payload=payload)
            self.assertEqual(review['replay']['total'], 3)
            self.assertEqual(review['replay']['observed'], 0)
            self.assertEqual(review['wiki'], [])
            prior = learning.dispatch(home, 'reviewer', True, payload=dict(replay_key='OPS-104'))
            self.assertEqual(prior['replay']['observed'], 1)
            self.assertEqual(prior['log'], review['log'])


if __name__ == '__main__':
    unittest.main()
