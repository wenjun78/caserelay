"""Daily triage uses current ticket facts and conservative worklog coverage."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import caserelay
import desk
import jira_read
import learning
import relay_core
from test_jira_read import config, issue
from test_sync import jira, settings


def page(*entries, **fields):
    return dict(dict(startAt=0, total=len(entries), worklogs=list(entries)), **fields)


class DailySummary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_off_by_default_with_no_implicit_worklog_import(self):
        record = issue(worklog=page(dict(created='2026-12-01T08:20:00Z')))
        get = Mock(return_value=dict(issues=[record], isLast=True))
        row, = jira_read.snapshot(config(), get)
        self.assertNotIn('worklog', get.call_args.args[1]['fields'].split(','))
        self.assertNotIn('worklog', row)
        for bad in (1, 'yes', [], None):
            with self.assertRaises(ValueError):
                jira_read.validate(config(include_worklogs=bad))

    def test_new_profile_can_request_dates_explicitly(self):
        answers = ['local', 'datacenter', 'https://example.invalid', 'managed', 'OPS', '30', '']
        with patch('builtins.input', side_effect=answers), contextlib.redirect_stdout(io.StringIO()):
            caserelay.setup(self.home, include_worklogs=True)
        cfg = json.loads((self.home/'config.json').read_text())
        self.assertIs(cfg['jira']['include_worklogs'], True)
        caserelay.check(cfg)

    def test_only_latest_visible_creation_day_retained_in_cloud_and_dc(self):
        # Work can be entered later than it happened. Input order is arbitrary.
        newest = dict(created='2026-12-02T04:25:00+0800', started='2026-11-27T12:00:00Z',
                      comment='private-note', author={'displayName': 'private-name'})
        older = dict(created='2026-12-01T14:15:00Z', updated='2026-12-03T10:00:00Z')
        src = issue(worklog=page(newest, older), updated='2026-12-03T10:00:00Z')
        for kind, opts in [('cloud', dict(isLast=True)), ('datacenter', dict(startAt=0, total=1))]:
            get = Mock(return_value=dict(issues=[src], **opts))
            row, = jira_read.snapshot(config(kind=kind, include_worklogs=True, include_routing=False), get)
            self.assertIn('worklog', get.call_args.args[1]['fields'].split(','))
            self.assertNotIn('assignee', get.call_args.args[1]['fields'].split(','))
            self.assertEqual(row['worklog'], dict(coverage='complete', last_day='2026-12-01'))
            self.assertNotIn('private-', str(row))
            self.assertNotIn('04:25', str(row))
            self.assertEqual(get.call_count, 1)

    def test_empty_is_distinct_from_hidden_or_partial(self):
        cfg = config(include_worklogs=True)
        def worklog(value):
            return jira_read._record(issue(worklog=value), cfg)['worklog']
        self.assertEqual(worklog(page()), dict(coverage='complete', last_day=None))
        valid = dict(created='2026-12-01T05:25:00Z')
        for bad in (None, {}, {'total': 0, 'worklogs': []}, page(total=False), page(startAt=None),
                    page(valid, total=2), page(valid, startAt=1), page(isLast=False), page(12),
                    page(valid, {}), page(dict(created='2026-12-01')), page(dict(created='2026-10-01T00:00:00Z')),
                    page(dict(valid, visibility={'role': 'group'})), page(dict(valid, public=False))):
            with self.subTest(bad=bad):
                self.assertEqual(worklog(bad), {'coverage': 'unknown'})

    def test_null_assignee_only_counts_when_authorized_and_present(self):
        for enabled in (False, True):
            for fields in ({}, dict(assignee=None), dict(assignee={}),
                           dict(assignee={'displayName': 'person@example.invalid', 'accountId': 'private'})):
                row = jira_read._record(issue(**fields), config(include_routing=enabled))
                self.assertEqual(bool(row.get('unassigned')), enabled and fields == {'assignee': None})
                self.assertNotIn('private', str(row))

    def test_assignment_changes_are_inbound_and_visible_in_both_roles(self):
        cfg = settings()
        cfg['jira']['include_worklogs'] = True
        item = issue(assignee=None, worklog=page(), status={'name': 'Open', 'statusCategory': {'key': 'new'}})
        relay_core.sync(cfg, self.home, jira(item))
        row, = learning.dispatch(self.home, 'a', False)['tickets']
        self.assertTrue(row['unassigned'])
        self.assertEqual(row['created'], '2026-11-30T22:05:00.000Z')
        item['fields'].update(assignee={'accountId': 'private', 'displayName': 'Alex Tan'},
                              status={'name': 'Assigned', 'statusCategory': {'key': 'indeterminate'}},
                              worklog=page(dict(created='2026-12-01T05:25:00Z', comment='private-note')))
        relay_core.sync(cfg, self.home, jira(item))
        for reviewer in (False, True):
            row, = learning.dispatch(self.home, 'a', reviewer)['tickets']
            self.assertEqual(row['status_name'], 'Assigned')
            self.assertEqual(row['assignee'], 'Alex Tan')
            self.assertFalse(row.get('unassigned'))
            self.assertEqual(row['worklog']['last_day'], '2026-12-01')
        self.assertNotIn('private-note', (self.home/'CaseRelay.html').read_text(encoding='utf8'))
        item['fields'].update(status={'name': 'Done', 'statusCategory': {'key': 'done'}})
        relay_core.sync(cfg, self.home, jira(item))
        row, = learning.dispatch(self.home, 'a', False)['tickets']
        self.assertNotIn('worklog', row)

    def test_rehearsal_shows_old_assigned_and_recent_unassigned(self):
        desk.rehearsal(self.home)
        state = desk.Desk(self.home, demo=True).call('state', {})
        open_rows = {t['key']: t for t in state['tickets'] if t['status'] == 'open'}
        old, new = open_rows['OPS-144'], open_rows['OPS-143']
        self.assertEqual(old['status_name'], 'Assigned')
        self.assertEqual(old['updated'][:10], '2026-06-16')
        self.assertIsNone(old['worklog']['last_day'])
        self.assertTrue(new['unassigned'])
        self.assertEqual(new['worklog']['last_day'], state['as_of'][:10])


if __name__ == '__main__':
    unittest.main()
