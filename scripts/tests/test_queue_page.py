"""Small browser responses, whole-snapshot filtering, no live Jira or model access."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import desk
import knowledge as kb
import learning
import queue_page


NOW = '2026-06-20T10:00:00Z'


def sample(i):
    key = f'OPS-{i}'
    fields = dict(basis='resolved' if i in (2, 4) else 'open', received='2026-06-01T06:00:00Z',
                  changed='2026-06-19T23:45:00Z', priority='Normal', issue_type='Incident',
                  assignee='Robin', jira_labels=['sample'], attachments=[], attachments_enabled=True)
    title = 'Queue issue ' + str(i)
    if i == 1:
        title = 'Component cost missing after import'
        fields.update(changed='2026-06-17T23:59:00Z', assignee='', unassigned=True,
                      status_name='Assigned', priority='Highest', jira_labels=['asia'],
                      attachments=[dict(id='1', size=35, name='receipt.csv', digest='file-id',
                                        excerpts=[dict(text='hidden attachment text')])])
    if i == 2:
        fields.update(changed=NOW, assignee='Lee', priority='P2', jira_labels=['asia'])
    if i == 3:
        fields.update(assignee='', changed='2026-06-13T08:00:00Z', priority='', attachments_enabled=False)
    if i == 4:
        fields.update(priority='Lowest')
    if i == 5:
        fields.update(changed=NOW, assignee='Lee', priority='中', jira_labels=['asia'])
    if i == 6:
        fields.update(investigation={'thread': [dict(line=6, text='A hidden comment about the pricing issue.')]})
    return kb.card('note', key+' · '+title, 'Hidden detail '+str(i), key, 'Jira issue', 0, '2026-06-19',
                   tickets=[key], **fields)


class QueuePageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / 'CaseRelay.html'
        self.cards = [sample(i) for i in range(1, 103)]
        self.publish()

    def publish(self):
        learning.refresh(self.home, self.cards, dict(as_of=NOW),
                         lambda: kb.write_index(self.cards, self.path, True))

    def read(self, reviewer=False, **options):
        return queue_page.read(self.home, 'reviewer' if reviewer else 'operator', reviewer, options)

    def keys(self, **opts):
        return [row['key'] for row in self.read(**opts)['tickets']]

    def test_slim_projection_and_no_model_or_guidance(self):
        with patch('guide.advise', side_effect=AssertionError), patch('learning.review_drafts', side_effect=AssertionError), \
                patch('localize.model_translate', side_effect=AssertionError):
            state = self.read(sort='key', direction=1)
        self.assertEqual(len(state['tickets']), 10)
        self.assertEqual(state['tickets'][0]['attachments'], [dict(name='receipt.csv')])
        self.assertEqual(state['tickets'][0]['labels'], [dict(name='missing-cost')])
        self.assertIn('pricing',state['queue_page']['labels'])
        for item in ('drafts', 'log', 'submissions', 'wiki', 'pricers'):
            self.assertEqual(state[item], [])
        for secret in ('file-id','Hidden detail','hidden attachment text','hidden comment',
                       'investigation','evidence','handlers','worklog','original'):
            self.assertNotIn(secret, json.dumps(state))

    def test_filters_before_status_and_stable_options(self):
        state = self.read(label='asia', owner='@Lee', status='open')
        page = state['queue_page']
        self.assertEqual(page['counts'], dict(all=2, open=1, resolved=1))
        self.assertEqual([r['key'] for r in state['tickets']], ['OPS-5'])
        self.assertEqual(page['total'], 102)
        self.assertEqual(set(page['owners']), {'!', '?', '@Lee', '@Robin'})
        self.assertIn('sample',page['labels'])
        self.assertEqual(self.keys(owner='?'), ['OPS-3'])
        self.assertEqual(self.keys(owner='!'), ['OPS-1'])
        self.assertEqual(self.keys(label='missing-cost'), ['OPS-1'])

    def test_thresholds_are_utc_and_unfiltered(self):
        for days, quiet in [(1, 99), (3, 2), (7, 1), (14, 0)]:
            page = self.read(q='no result', page=50, days=days)['queue_page']
            self.assertEqual(page['page'], 1)
            self.assertEqual(page['metrics'], dict(open=100, unassigned=1, quiet=quiet, touched=2))
            self.assertEqual(page['counts'],dict(all=0, open=0, resolved=0))

    def test_search_includes_filename_translation_summary_and_all_words(self):
        self.assertEqual(self.keys(q='Receipt.cSV  incident  assigned'), ['OPS-1'])
        self.assertEqual(self.keys(q='hidden Detail 102'), ['OPS-102'])
        self.assertEqual(self.keys(q='parent unseen'), [])
        self.assertEqual(self.keys(q='attachment text'), [])
        self.assertEqual(self.keys(q='隐藏'), [])
        self.assertEqual(self.keys(q='导入后组件成本缺失',lang='zh'), ['OPS-1'])
        row, = self.read(q='cost import',lang='zh')['tickets']
        self.assertEqual(row['title'], '导入后组件成本缺失')

    def test_sorting_natural_order_missing_last_and_clamped_page(self):
        self.assertEqual(self.keys(sort='key',direction=1), [f'OPS-{i}' for i in range(1,11)])
        self.assertEqual(self.keys(sort='key', direction=-1, page=999), ['OPS-2','OPS-1'])
        self.assertEqual(self.keys(sort='summary', direction=1, q='Queue issue', page=0)[0], 'OPS-2')
        self.assertEqual(self.keys(sort='priority',direction=1)[:2],['OPS-1','OPS-2'])
        self.assertEqual(self.keys(sort='priority',direction=-1)[0], 'OPS-4')
        for direction in (1,-1):
            for sort in ('priority','files'):
                self.assertEqual(self.keys(sort=sort,direction=direction,page=3,size=50)[-1], 'OPS-3')
            self.assertEqual(self.keys(sort='assignee',direction=direction,page=5,size=25), ['OPS-1','OPS-3'])
        self.assertEqual(self.keys(sort='files',direction=-1)[0], 'OPS-1')
        self.assertEqual(self.keys(sort='status',direction=1)[0], 'OPS-1')
        self.assertEqual(self.keys()[:2], ['OPS-2','OPS-5'])

    def test_review_indicator_counts_only_no_private_threads(self):
        learning.dispatch(self.home, 'author', False, 'submit_item',
                          dict(category='idea', text='Feedback should stay private.'))
        with patch('learning.records', side_effect=AssertionError):
            reviewer = self.read(reviewer=True)
            analyst = self.read()
        self.assertEqual(analyst['queue_page']['awaiting'],0)
        self.assertEqual(reviewer['queue_page']['awaiting'],3)
        self.assertNotIn('Feedback should stay private', str(reviewer))
        rev = next(d['rev'] for d in learning.dispatch(self.home,'reviewer',True)['drafts'] if d['key']=='OPS-2')
        learning.dispatch(self.home,'reviewer',True,'reject',dict(key='OPS-2',rev=rev,reason='Insufficient detail.'))
        self.assertEqual(self.read(reviewer=True)['queue_page']['awaiting'],2)

    def test_pagination_is_read_only_and_marker_uses_same_snapshot(self):
        def mark(db, actor, reviewer):
            self.assertTrue(db.in_transaction)
            return [actor,reviewer,db.execute('SELECT as_of FROM meta').fetchone()[0]]
        before = (self.home/learning.DB).read_bytes()
        state = queue_page.read(self.home, 'operator', False, {}, marker=mark)
        self.assertEqual(state['marker'], ['operator',False,NOW])
        self.assertEqual(before, (self.home/learning.DB).read_bytes())

    def test_small_queue_and_mismatched_snapshot(self):
        self.cards = self.cards[:100]
        self.publish()
        self.assertEqual(self.read()['queue_page']['total'],100)
        self.cards.pop()
        self.publish()
        self.assertIsNone(self.read())
        kb.write_index(self.cards[:-1], self.path, True)
        with self.assertRaisesRegex(ValueError, 'snapshot changed'):
            self.read()

    def test_live_desk_applies_account_policy_and_small_profile_fallback(self):
        (self.home/'desk.json').write_text('{"reviewers":["riley"]}', encoding='utf8')
        client = desk.Desk(self.home, senior=True)
        client.actor = 'riley'
        page = client.call('queue', {'sort':'key', 'direction':1, 'size':25, 'page':2})
        self.assertEqual(len(page['tickets']), 25)
        self.assertEqual(page['tickets'][0]['key'], 'OPS-26')
        self.assertEqual(page['marker'], client.call('pulse', {})['marker'])
        client.actor = 'other'
        with self.assertRaises(ValueError):
            client.call('queue', {})
        self.cards = self.cards[:5]
        self.publish()
        small = desk.Desk(self.home).call('queue', {})
        self.assertNotIn('queue_page', small)
        self.assertEqual(len(small['tickets']), 5)
        self.assertIn('evidence', small['tickets'][0])

    def test_unbounded_or_invalid_input_rejected(self):
        for invalid in (dict(page=True),dict(size=500),dict(direction=0),dict(days=-1),
                        dict(lang='fr'),dict(owner=['@Lee']),dict(q='x'*1501),dict(sort='evidence'),
                        dict(label=3),dict(status='extra')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.read(**invalid)
