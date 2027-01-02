"""Daily snapshots from synthetic Jira responses. No host connection or real profile."""
import contextlib
import csv
from datetime import datetime, timezone, timedelta
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import caserelay
import daily_history
import relay_core
from test_daily import page
from test_jira_read import issue
from test_sync import jira, settings

NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)


class DailyHistory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cfg = dict(settings(), daily_history=True)
        self.cfg['jira']['include_worklogs'] = True
        self.item = issue(summary='Only in the approved profile', assignee=None,
                          status={'name': '已分配', 'statusCategory': {'key': 'new'}},
                          worklog=page())

    def sync(self, *items, now=NOW):
        return relay_core.sync(self.cfg, self.home, jira(*items), now=now)

    def test_mirrors_three_utc_day_filters_and_omits_ticket_details(self):
        recent = issue('OPS-2', created='2026-12-03T19:15:00-0400',
                       updated='2026-12-03T20:00:00-0400',
                       worklog=page(dict(created='2026-12-03T23:30:00Z')))
        partial = issue('OPS-3', worklog=page(total=1), updated='2026-12-04T06:00:00+0800')
        closed = issue('OPS-4', status={'statusCategory': {'key': 'done'}},
                       created='2026-12-04T08:00:00+0800', updated='2026-12-04T08:00:00+0800')
        stats = self.sync(self.item, recent, partial, closed)
        expected = dict(day='2026-12-04', as_of=stats['as_of'], open=3, assigned=1,
                        unassigned=1, no_update=1, no_worklog=1, unknown_worklog=1,
                        new_today=1, updated_today=2, resolved=1)
        self.assertEqual(daily_history.read(self.home, stats['as_of']), [expected])
        self.assertEqual(daily_history.read(self.home, '2026-12-05T00:10:00Z'), [])
        for fmt in ('csv', 'json'):
            out = io.StringIO()
            daily_history.export(self.home, out, fmt)
            raw = out.getvalue()
            self.assertNotIn('profile', raw)
            self.assertNotIn('OPS-', raw)
            if fmt == 'json':
                self.assertEqual(json.loads(raw), [expected])
            else:
                self.assertEqual(list(csv.DictReader(io.StringIO(raw))),
                                 [{k: str(v) for k,v in expected.items()}])

    def test_missing_or_future_worklog_unknown_and_unknown_not_zero(self):
        self.sync(issue('OPS-2'), issue('OPS-3', worklog=page(dict(created='2026-12-07T09:00:00Z'))))
        row, = daily_history.read(self.home)
        self.assertEqual(row['unknown_worklog'], 2)
        self.assertIsNone(row['no_worklog'])
        self.sync()
        row, = daily_history.read(self.home)
        self.assertEqual(row['no_worklog'], 0)

    def test_latest_success_each_day_replaces_and_rolls_off_without_backfill(self):
        self.sync(self.item)
        latest = self.sync(now=NOW + timedelta(hours=23))
        row, = daily_history.read(self.home)
        self.assertEqual(row['as_of'], latest['as_of'])
        self.assertEqual(row['open'], 0)
        self.sync(self.item, now=NOW + timedelta(days=89))
        self.assertEqual(len(daily_history.read(self.home)), 2)
        self.sync(now=NOW + timedelta(days=90))
        self.assertEqual([row['open'] for row in daily_history.read(self.home)], [1, 0])

    def test_failed_search_or_publication_preserves_previous_day(self):
        self.sync(self.item)
        before = daily_history.read(self.home)
        with self.assertRaises(ValueError):
            relay_core.sync(self.cfg, self.home, lambda *_: {}, now=NOW+timedelta(days=1))
        with patch('knowledge.write_index', side_effect=OSError('disk')), self.assertRaises(OSError):
            self.sync(now=NOW + timedelta(days=1))
        self.assertEqual(daily_history.read(self.home), before)

    def test_disabled_by_default_and_wipes_aggregates_when_turned_off(self):
        self.assertEqual(daily_history.read(self.home), [])
        self.assertFalse((self.home / daily_history.DATABASE).exists())
        del self.cfg['daily_history']
        self.sync(self.item)
        self.assertEqual(daily_history.read(self.home), [])
        self.cfg['daily_history'] = True
        self.sync(self.item)
        self.assertTrue(daily_history.read(self.home))
        self.cfg['daily_history'] = False
        self.sync(self.item)
        self.assertEqual(daily_history.read(self.home), [])

    def test_cli_output_is_local_only(self):
        for invalid in ('yes', 1, None):
            with self.assertRaises(ValueError):
                caserelay.check(dict(self.cfg, daily_history=invalid))
        (self.home/'config.json').write_text(json.dumps(self.cfg))
        self.sync(self.item)
        with patch('sys.argv', ['caserelay.py', 'daily', '--home', str(self.home), '--format', 'csv']), \
             patch('caserelay.client') as client, patch('caserelay.jira_auth') as auth, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(caserelay.main(), 0)
            client.assert_not_called()
            auth.assert_not_called()
        self.assertIn('day,as_of,open,assigned', output.getvalue())

    def test_history_rejects_non_numeric_counts(self):
        self.sync(self.item)
        with contextlib.closing(sqlite3.connect(self.home / daily_history.DATABASE)) as db, db:
            db.execute("UPDATE daily_queue SET open='unexpected'")
        with self.assertRaises(ValueError):
            daily_history.export(self.home, io.StringIO(), 'csv')
