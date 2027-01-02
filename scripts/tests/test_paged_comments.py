"""Fictional discussion windows on both Jira REST versions."""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import caserelay
import investigation
import jira_read
import learning
import relay_api
import relay_core
from test_jira_read import config, issue, adf
from test_sync import settings


def comment(n, body=None, **extra):
    at = datetime(2026, 12, 1, 6, tzinfo=timezone.utc) + timedelta(seconds=n)
    return dict(id=str(n), created=at.isoformat(), body=body or f'Verification: Matched batch {n}.', **extra)


def page(*rows, start=0, total=None, **extra):
    return dict(comments=list(rows), startAt=start, total=total if total is not None else len(rows), **extra)


def paged(**settings):
    return config(include_comments=True, page_comments=True, **settings)


def search(item):
    return dict(issues=[item], isLast=True, startAt=0, total=1)


class PagedDiscussion(unittest.TestCase):
    def test_explicit_setup_only(self):
        answers = ['test', 'datacenter', 'https://tracker.example.invalid', 'managed', 'OPS', '75', '']
        with tempfile.TemporaryDirectory() as home, patch('builtins.input', side_effect=answers), \
             contextlib.redirect_stdout(io.StringIO()):
            caserelay.setup(Path(home), page_comments=True, daily_history=True)
            cfg = json.loads((Path(home)/'config.json').read_text())
        caserelay.check(cfg)
        self.assertIs(cfg['jira']['include_comments'], True)
        self.assertIs(cfg['jira']['page_comments'], True)
        self.assertIs(cfg['daily_history'], True)
        for bad in (config(page_comments=True), dict(paged(), page_comments='yes'),
                    dict(paged(), page_comments=1)):
            with self.assertRaises(ValueError):
                jira_read.validate(bad)

    def test_inline_only_is_unchanged_and_complete_windows_need_no_extra_reads(self):
        incomplete = page(comment(1), total=7)
        fetch = Mock(return_value=search(issue(comment=incomplete)))
        row, = jira_read.snapshot(config(include_comments=True), fetch)
        self.assertNotIn('comment_pagination', row)
        self.assertEqual(row['comment_coverage'], 'partial')
        self.assertEqual(fetch.call_count, 1)
        inline = page(*(comment(n) for n in range(20)))
        fetch = Mock(return_value=search(issue(comment=inline)))
        row, = jira_read.snapshot(paged(), fetch)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(row['comment_pagination']['pages'], 0)
        self.assertEqual(len(row['comment_ranges']), 20)
        self.assertEqual(row['comment_coverage'], 'selected')

    def test_cloud_and_datacenter_fetch_and_rebuild_only_allowed_excerpts(self):
        for kind, version in [('cloud', 3), ('datacenter', 2)]:
            item = issue(comment=page(comment(8, 'Root cause: OldWindow.'), total=9))
            hidden = [comment(1, 'Root cause: Hidden.', visibility={'type': 'role'}),
                      comment(2, 'Root cause: Hidden.', jsdPublic=False),
                      comment(3, 'Root cause: Hidden.', properties=[
                          {'key':'sd.public.comment', 'value': {'internal':True}}]),
                      comment(4, 'Root cause: Hidden.\naddress@example.invalid'),
                      comment(5, 'Root cause: Hidden.\nSELECT item FROM demo.catalog')]
            get = Mock(side_effect=[
                search(item),
                page(comment(9, adf('Verification: Compared the totals.'), author={'name':'Hidden'}),
                     comment(7, 'Resolution: Kept the parent amount.'), total=8),
                page(comment(6, '根因：上级部件已包含该金额'), *hidden, start=2, total=8)])
            row, = jira_read.snapshot(paged(kind=kind), get)
            timeline = relay_core.summarize(row)['focus']['investigation']
            self.assertEqual(timeline['pagination'], dict(mode='paged', scanned=8, retained=3,
                                                           pages=2, total=8, truncated=False))
            self.assertEqual(timeline['coverage'], 'selected')
            self.assertTrue(all(timeline[k] for k in ('cause', 'resolution', 'verification')))
            self.assertEqual(timeline['thread'][0]['text'], '根因：上级部件已包含该金额')
            for segment in timeline['thread']:
                self.assertEqual(row['text'].splitlines()[segment['line']-1], segment['text'])
            for value in ['Hidden', 'OldWindow', 'example.invalid', 'SELECT item']:
                self.assertNotIn(value, str(row))
            calls = [c.args for c in get.call_args_list[1:]]
            self.assertEqual([u for u, q in calls],
                             [f'https://tracker.example.test/jira/rest/api/{version}/issue/OPS-123/comment'] * 2)
            self.assertEqual([q['startAt'] for u,q in calls], [0, 2])
            self.assertTrue(all(q['orderBy'] == '-created' and q['expand'] == 'properties' for u,q in calls))

    def test_missing_and_empty_distinct_from_hidden(self):
        for rows, outcome in [(page(), 'empty'), (page(comment(1, restricted=True)), 'partial')]:
            fetch = Mock(side_effect=[search(issue()), rows])
            item, = jira_read.snapshot(paged(), fetch)
            self.assertEqual(item['comment_coverage'], outcome)
            self.assertEqual(item['comment_ranges'], [])

    def test_paging_bounds_and_latest_excerpts(self):
        def fetch(url, params):
            if 'jql' in params:
                return search(issue())
            start = params['startAt']
            return page(*(comment(230-n) for n in range(start, start+50)), start=start, total=230)
        row, = jira_read.snapshot(paged(), fetch)
        result = relay_core.summarize(row)['focus']['investigation']
        self.assertEqual(result['pagination'], dict(mode='paged', pages=4, total=230, scanned=200,
                                                     retained=investigation.PAGED_LIMIT, truncated=True))
        self.assertEqual(result['coverage'], 'partial')
        self.assertEqual(len(result['thread']), investigation.PAGED_LIMIT)
        self.assertEqual(result['thread'][-1]['text'], 'Verification: Matched batch 230.')
        self.assertNotIn('batch 182.', row['text'])

    def test_malformed_pages_or_drift_block_incomplete_sync(self):
        first = page(comment(12), total=2)
        for second in [page(comment(12), start=1, total=2), page(comment(3), start=1, total=3),
                       page(comment(3), total=2), page(comment(9), start=1, total=2, isLast=False),
                       page(comment(3), start=1, total=2, warningMessages=['partial']),
                       page(start=1, total=2), page({}, start=1, total=2), {}]:
            with self.subTest(page=second), self.assertRaises(ValueError):
                next(jira_read.snapshot(paged(), Mock(side_effect=[search(issue()), first, second])))
        fetch = Mock(return_value=search(issue('OTHER-1')))
        with self.assertRaises(ValueError):
            next(jira_read.snapshot(paged(), fetch))
        self.assertEqual(fetch.call_count, 1)

    def test_sync_failure_preserves_history_and_restricted_comment_is_retracted(self):
        cfg = settings()
        cfg['jira'].update(page_comments=True, include_comments=True)
        item = issue()
        msg = comment(2, 'Root cause: LateRelease.')
        with tempfile.TemporaryDirectory() as home:
            target = Path(home) / 'CaseRelay.html'
            relay_core.sync(cfg, home, Mock(side_effect=[search(item), page(msg)]))
            previous = target.read_bytes()
            self.assertIn(b'LateRelease', previous)
            state = learning.dispatch(home, 'reader', False)
            self.assertEqual(state['tickets'][0]['investigation']['pagination']['retained'], 1)
            with self.assertRaises(TimeoutError):
                relay_core.sync(cfg, home, Mock(side_effect=[search(item), TimeoutError()]))
            self.assertEqual(target.read_bytes(), previous)
            relay_core.sync(cfg, home, Mock(side_effect=[search(item), page(dict(msg, isPrivate=True))]))
            self.assertNotIn(b'LateRelease', target.read_bytes())

    def test_reader_accepts_only_exact_approved_request(self):
        cfg = paged(kind='datacenter')
        url = jira_read.comment_url(cfg, 'OPS-1')
        query = jira_read.comment_query(0)
        opener, token = Mock(), Mock(return_value='test')
        get = relay_api.client(token, cfg, opener=opener)
        for target, params in [(url.replace('OPS-1','OTHER-1'), query), (url, {}), (url+'/',query),
                               (url.replace('tracker.', 'different.'), query), (url, dict(query, startAt=-1)),
                               (url, dict(query, extra='field'))]:
            with self.assertRaises(ValueError):
                get(target, params)
        with self.assertRaises(ValueError):
            relay_api.client(token, dict(cfg, page_comments=False), opener=opener)(url, query)
        token.assert_not_called()
        response = Mock(status=200)
        response.geturl.side_effect = lambda: opener.open.call_args.args[0].full_url
        response.read.return_value = b'{"comments":[]}'
        opener.open.return_value = contextlib.nullcontext(response)
        self.assertEqual(get(url, query), {'comments': []})
        self.assertEqual(opener.open.call_args.args[0].get_method(), 'GET')
