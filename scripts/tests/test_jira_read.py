"""Synthetic Jira response tests. No live request or account required."""
import unittest
from unittest.mock import Mock

import jira_read as jira


def config(**overrides):
    return dict({'base_url': 'https://tracker.example.test/jira/', 'kind': 'cloud',
                 'projects': ['OPS', 'OPS2'], 'days': 90, 'max_issues': 50}, **overrides)


def issue(key='OPS-123', **overrides):
    return {'key': key, 'fields': dict({
        'summary': 'Component cost unavailable', 'description': 'Check the release window.',
        'created': '2026-12-01T06:05:00.000+0800', 'updated': '2026-12-01T09:30:00Z',
        'status': {'statusCategory': {'key': 'new'}}, 'project': {'key': key.split('-')[0]},
        'resolution': None}, **overrides)}


def adf(text):
    return {'type': 'doc', 'version': 1, 'content': [
        {'type': 'paragraph', 'content': [
            {'type': 'text', 'text': text, 'marks': [{'type': 'link', 'attrs': {'href': 'ignore'}}]},
            {'type': 'mention', 'attrs': {'id': 'ignore'}},
            {'type': 'hardBreak'}, {'type': 'text', 'text': '再次核对成本'}]}]}


class TestJira(unittest.TestCase):
    def test_cloud_paging_and_fields(self):
        base = 'https://api.atlassian.com/ex/jira/12345678-aaaa-4000-9000-bbbbbbbbbbbb'
        get = Mock(side_effect=[
            {'issues': [issue()], 'isLast': False, 'nextPageToken': 'opaque+=/%'},
            {'issues': [], 'isLast': False, 'nextPageToken': 'more'},
            {'issues': [issue(), issue('OPS2-17', description=adf('Finding: late release'),
                                      resolution={'name': 'Fixed'},
                                      status={'statusCategory': {'key': 'done'}})], 'isLast': True}])
        result = list(jira.snapshot(config(base_url=base), get))
        self.assertEqual([r['id'] for r in result], ['jira:OPS-123', 'jira:OPS2-17'])
        self.assertEqual([r['status'] for r in result], ['open', 'resolved'])
        self.assertEqual(result[0]['when'], '2026-11-30T22:05:00.000Z')
        self.assertEqual(result[0]['updated'], '2026-12-01T09:30:00.000Z')
        self.assertNotIn('ignore', str(result))
        self.assertIn('再次核对成本', result[1]['text'])
        self.assertIn('Fixed', result[1]['text'])
        args = [c.args for c in get.call_args_list]
        self.assertEqual([a[0] for a in args], [base + '/rest/api/3/search/jql'] * 3)
        self.assertEqual([a[1].get('nextPageToken') for a in args], [None, 'opaque+=/%', 'more'])
        self.assertEqual(args[0][1]['jql'],
                         'project IN ("OPS", "OPS2") AND updated >= "-90d" ORDER BY created ASC, key ASC')
        self.assertNotIn('comment', args[0][1]['fields'])
        self.assertNotIn('startAt', args[0][1])

    def test_datacenter_server_page_limit(self):
        get = Mock(side_effect=[{'startAt': 0, 'total': 2, 'maxResults': 1, 'issues': [issue()]},
                                {'startAt': 1, 'total': 2, 'issues': [issue('OPS-543')]}])
        result = list(jira.snapshot(config(kind='datacenter'), get))
        self.assertEqual(len(result), 2)
        self.assertEqual(get.call_args.args[0], 'https://tracker.example.test/jira/rest/api/2/search')
        self.assertEqual([c.args[1]['startAt'] for c in get.call_args_list], [0, 1])

    def test_comment_visibility_and_reopened_status(self):
        comments = [{'body': 'Unrelated chatter'}, {'body': adf('根因：发布延迟')},
                    {'body': 'Fixed for requester', 'visibility': {'type': 'role'}},
                    {'body': 'Confirmed, internal', 'jsdPublic': False},
                    {'body': 'Confirmed, confidential', 'public': False}]
        row = issue(comment={'comments': comments}, resolution={'name': 'Fixed'})
        get = Mock(return_value={'isLast': True, 'issues': [row]})
        record, = jira.snapshot(config(include_comments=True), get)
        self.assertEqual(record['status'], 'open')
        self.assertIn('comment', get.call_args.args[1]['fields'])
        self.assertIn('根因', record['text'])
        for absent in ['chatter', 'requester', 'internal', 'confidential', 'ignore']:
            self.assertNotIn(absent, record['text'])
        self.assertNotIn('根因', next(jira.snapshot(config(), get))['text'])

    def test_empty_snapshot(self):
        for kind, page in [('cloud', {'isLast': True, 'issues': []}),
                           ('datacenter', {'total': 0, 'startAt': 0, 'issues': []})]:
            self.assertEqual(list(jira.snapshot(config(kind=kind), Mock(return_value=page))), [])

    def test_invalid_scope(self):
        get = Mock()
        for field, values in {
            'base_url': ['http://tracker.example.test', 'https://x@y/', 'https://a.test:88888/',
                         'https://a.test/../', 'https://a.test/path?bad', 'https://a.test/jira#test'],
            'projects': [[], ['OPS', 'OPS'], ['OPS") OR project IN ("OTHER'], 'ALL', ['ops']],
            'days': [0, True, 366, '30'], 'max_issues': [0, '2', 10001],
            'kind': ['other'], 'include_comments': [1, 'true']}.items():
            for val in values:
                with self.subTest(field=field, val=val), self.assertRaises(ValueError):
                    list(jira.snapshot(config(**{field: val}), get))
        get.assert_not_called()

    def test_bad_api_responses_yield_nothing(self):
        first = {'issues': [issue()], 'isLast': False, 'nextPageToken': 'A'}
        dc = {'startAt': 0, 'total': 2, 'issues': [issue()]}
        for kind, pages in [
            ('cloud', [first, {}]), ('cloud', [first, first]),
            ('cloud', [first, {'issues': [], 'isLast': False}]),
            ('cloud', [first, {'issues': [], 'isLast': True, 'nextPageToken': 'B'}]),
            ('cloud', [first, {'issues': [issue(summary='Changed')], 'isLast': True}]),
            ('cloud', [{'issues': [], 'isLast': True, 'warningMessages': ['a warning']}]),
            ('cloud', [{'issues': [issue('OTHER-4')], 'isLast': True}]),
            ('cloud', [{'issues': [issue(project={'key': 'OTHER'})], 'isLast': True}]),
            ('cloud', [{'issues': [issue(created='2026-11-10T12:00:00')], 'isLast': True}]),
            ('cloud', [{'issues': [issue('OPS-1'), issue('OPS-2'), issue('OPS-3')], 'isLast': True}]),
            ('datacenter', [dc, {'startAt': 1, 'total': 2, 'issues': []}]),
            ('datacenter', [dc, {'startAt': 1, 'total': 1, 'issues': []}]),
            ('datacenter', [dc, {'startAt': 1, 'total': 2, 'issues': [issue()]}]),
            ('datacenter', [dc, {'startAt': 2, 'total': 2, 'issues': [issue('OPS-2')]}]),
            ('datacenter', [{'startAt': 0, 'issues': []}]),
            ('datacenter', [{'startAt': 0, 'total': 3, 'issues': [issue()]}])]:
            with self.subTest(kind=kind, pages=pages), self.assertRaises(ValueError):
                next(jira.snapshot(config(kind=kind, max_issues=2), Mock(side_effect=pages)))

    def test_transport_failure_cannot_emit_partial_snapshot(self):
        get = Mock(side_effect=[{'issues': [issue()], 'nextPageToken': 'A'}, TimeoutError()])
        with self.assertRaises(TimeoutError):
            next(jira.snapshot(config(), get))


if __name__ == '__main__':
    unittest.main()
