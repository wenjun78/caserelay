"""Synthetic Jira timelines. No connections or live tokens."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import caserelay
import jira_read
import knowledge as kb
import relay_core
from test_jira_read import issue, adf, config
from test_sync import settings, jira


def read(comments, enabled=True, **fields):
    row = jira_read._record(issue(comment=comments, **fields), config(include_comments=enabled))
    return row, relay_core.summarize(row, track_evidence=True)


class Investigation(unittest.TestCase):
    def test_default_no_comments_and_explicit_description(self):
        item = issue(description='Scope: MY ERP\r\n根因：批次延迟\n解决方案：重新处理\n验证：总额一致',
                     comment={'comments':[{'body':'Resolution: Hidden outcome.'}]})
        get = Mock(return_value={'issues':[item], 'isLast':True})
        row, = jira_read.snapshot(config(), get)
        fields = get.call_args.args[1]['fields'].split(',')
        self.assertNotIn('comment', fields)
        self.assertIn('labels', fields)
        view = relay_core.summarize(row)['focus']['investigation']
        self.assertNotIn('Hidden', str(row))
        self.assertEqual(view['coverage'], 'disabled')
        self.assertEqual(view['thread'], [])
        for group, n in [('cause',2),('resolution',3),('verification',4)]:
            self.assertEqual(view[group], [dict(line=n, date='', text=row['text'].splitlines()[n-1])])

    def test_complete_missing_and_partial_windows(self):
        msg = {'body':'Cause: Late catalog.'}
        for bundle, status in [(None,'partial'), ({},'partial'), ({'comments':[]},'empty'),
                               ({'comments':[{'body':'hi'}]},'empty'),
                               ({'comments':[msg], 'total':4},'partial'),
                               ({'comments':[msg], 'startAt':2},'partial'),
                               ({'comments':[msg], 'isLast':False},'partial'),
                               ({'comments':[msg], 'total':1},'selected')]:
            with self.subTest(bundle=bundle):
                _, packet = read(bundle)
                self.assertEqual(packet['focus']['investigation']['coverage'], status)

    def test_utc_chronology_original_line_numbers_and_unrelated_lines(self):
        comments = [
            {'body':'Resolution: Reloaded the missing component.\r\n\r\nVerification: Compared totals.',
             'created':'2026-12-04T01:00:00Z'},
            {'body':adf('根因：组件发布时间延迟'), 'created':'2026-12-04T08:05:00+0800'},
            {'body':'Hi team\nQuestion: Which price is used on the quote?\nThanks\nPersonal Signature',
             'created':'2026-12-03T07:00:00Z'},
            {'body':'Request: Check the pricing date.', 'created':'2026-12-03T08:00:00Z'}]
        row, packet = read({'comments':comments}, resolution={'name':'Fixed'})
        view = packet['focus']['investigation']
        self.assertEqual(view['coverage'], 'selected')
        self.assertEqual([e['text'].split(':')[0] for e in view['thread']],
                         ['Question','Request','根因：组件发布时间延迟','Resolution'])
        self.assertEqual(view['cause'][0]['date'],'2026-12-04T00:05:00.000Z')
        self.assertEqual(view['verification'][0]['line'], view['resolution'][0]['line']+2)
        self.assertNotIn('Personal Signature',str(row))
        self.assertNotIn('ignore',str(row))
        for group in ('thread','cause','resolution','verification'):
            for e in view[group]:
                self.assertEqual(set(e), {'line','date','text'})
                self.assertEqual(row['text'].splitlines()[e['line']-1],e['text'])
                if group != 'thread':
                    self.assertTrue(any(ev['line']==e['line'] for ev in packet['evidence']))
        self.assertTrue(all('investigation' not in card for card in packet['evidence']))

    def test_latest_twelve_in_chronological_order(self):
        comments = [dict(body=f'Root cause: Mapping {n}.',created=f'2026-12-{n:02d}T11:30:00Z')
                    for n in range(16,0,-1)]
        row, packet = read({'comments':comments})
        view = packet['focus']['investigation']
        self.assertEqual(view['coverage'], 'partial')
        self.assertEqual(len(view['thread']),12)
        self.assertEqual(view['thread'], view['cause'])
        self.assertEqual(view['thread'][0]['text'], 'Root cause: Mapping 5.')
        self.assertEqual(view['thread'][-1]['text'], 'Root cause: Mapping 16.')
        self.assertNotIn('Mapping 4.', str(row))

    def test_public_only_and_author_metadata_never_used(self):
        flags = [
            {'visibility':{'type':'role'}}, {'visibility':{}}, {'jsdPublic':False},
            {'isPublic':False}, {'public':False}, {'internal':True}, {'isInternal':True},
            {'private':True}, {'isPrivate':True}, {'restricted':True}, {'isRestricted':True},
            {'properties':[{'key':'sd.public.comment','value':{'internal':True}}]},
            {'properties':[{'key':'jira.servicedesk.internal.comment','value':'true'}]}]
        comments = [dict(body='Root cause: MaskedExample.', **flag) for flag in flags]
        comments += [dict(body='Verification: Test data matched.', author={'displayName':'Hidden Author'},
                          updateAuthor={'accountId':'Hidden ID'}, created='unknown')]
        row, packet = read({'comments':comments})
        self.assertNotIn('MaskedExample',str([row,packet]))
        self.assertNotIn('Hidden',str([row,packet]))
        self.assertEqual(packet['focus']['investigation']['thread'],
                         [dict(line=4,date='',text='Verification: Test data matched.')])

    def test_sensitive_comments_dropped_before_text_assembly(self):
        bad = ['demo@example.invalid','[~accountid:sample]','api_key=value','token: local','password=mock',
               'bearer mock', 'https://example.invalid','jdbc:sample','密码：示例','192.0.2.1',
               'SELECT id FROM catalog WHERE sku = 3', 'private note','credential=drop']
        row, packet = read({'comments':[dict(body='Resolution: MaskedExample.\n'+fragment) for fragment in bad]})
        self.assertNotIn('MaskedExample',str([row,packet]))
        self.assertEqual(packet['focus']['investigation']['thread'], [])

    def test_labels_literal_short_private_and_filtered(self):
        labels = ['ERP','ERP','price-sync','MY_cost','价格','product2.0','a' * 33,
                  'x..y','.prefix','suffix.','demo@example.invalid','https://invalid.test','api_key',
                  'token','909900','someone else','user1234567','secret','<script>','',None,{}]
        row, packet = read(None, enabled=False, labels=labels)
        self.assertEqual(packet['focus']['jira_labels'], ['ERP','price-sync','MY_cost','价格','product2.0'])
        self.assertEqual(row['jira_labels'], packet['focus']['jira_labels'])
        _, packet = read(None, labels='not-a-list')
        self.assertEqual(packet['focus']['jira_labels'],[])

    def test_generic_closure_never_creates_a_fix(self):
        row, packet = read({'comments':[dict(body=c) for c in
                            ('Fixed','Resolved.','已解决','Resolution: Fixed','Verification: Done.')]},
                           description='Root cause: unknown\nResolution: fixed\nVerification: TBD',
                           status={'statusCategory':{'key':'done'}},resolution={'name':'Fixed'})
        self.assertEqual(row['status'],'resolved')
        self.assertEqual(packet['focus']['investigation'],
                         dict(thread=[],cause=[],resolution=[],verification=[],coverage='empty'))
        self.assertFalse(packet['evidence'])

    def test_unlabeled_outcomes_and_pricers_remain_candidate_evidence(self):
        body='\n'.join(f'Symptom: Price missing on item {n}' for n in range(15))
        comments = [dict(body='MY ERP pricer: Mei Lin'), dict(body='定价负责人：王明'),
                    dict(body='We refreshed the stale quote and recalculated its total.')]
        row, packet = read({'comments':comments}, description=body)
        view=packet['focus']['investigation']
        self.assertFalse(view['resolution'] or view['cause'] or view['verification'])
        candidates=[c for c in packet['evidence'] if c['basis']=='candidate']
        self.assertEqual([c['summary'] for c in candidates],[c['body'] for c in comments])
        self.assertTrue(any(c.get('role')=='price' for c in packet['evidence']))
        for e in candidates:
            self.assertEqual(row['text'].splitlines()[e['line']-1],e['summary'])

    def test_comment_contacts_keep_source_date_even_after_description_signature(self):
        comments = [dict(body='MY ERP pricer: Mei Lin'),
                    dict(body='MY ERP pricer: Ali Tan',created='2026-11-29T01:30:00+0800')]
        row, packet = read({'comments':comments},description='Question about the quote.\nThanks')
        people = [c for c in packet['evidence'] if c['kind']=='contact']
        self.assertEqual([(c['name'],c['date']) for c in people],[('Mei Lin',''),('Ali Tan','2026-11-28')])
        for p in people:
            self.assertEqual(row['text'].splitlines()[p['line']-1],p['summary'])
            self.assertNotEqual(p['date'],row['updated'][:10])

    def test_malformed_and_oversize_messages_do_not_hide_other_evidence(self):
        _, packet = read({'comments':[dict(body={'type':'broken'}),dict(body='Fixed ' + 'abc '*400),
                                     dict(body='Fix: Refreshed the quote.')]})
        details = packet['focus']['investigation']
        self.assertEqual(details['coverage'],'partial')
        self.assertEqual(len(details['resolution']),1)

    def test_sync_retracts_no_longer_visible_comment(self):
        cfg = settings()
        cfg['jira']['include_comments']=True
        comment = {'body':'Root cause: WithheldLater.'}
        item = issue(comment={'comments':[comment]},labels=['pricer'])
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/'CaseRelay.html'
            relay_core.sync(cfg,tmp,jira(item))
            self.assertIn('WithheldLater',target.read_text(encoding='utf-8'))
            comment['jsdPublic']=False
            relay_core.sync(cfg,tmp,jira(item))
            self.assertNotIn('WithheldLater',target.read_text(encoding='utf-8'))
            self.assertEqual(kb.load_index(target)[0]['investigation']['thread'],[])

    def test_replay_fixture_shape_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            out = Path(tmp)/'replay.html'
            caserelay.demo(out)
            self.assertEqual(kb.load_index(out),kb.load_index(kb.REF/'CaseRelay_Demo.html'))
