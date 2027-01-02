"""Only server-selected visible line IDs may contribute to a discussion analysis."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import desk
import discussion
import learning
import relay_core
from test_jira_read import issue
from test_sync import jira, settings

CONFIG = dict(model='test-local', port=8123)
EMPTY = dict(cause=[], resolution=[], verification=[])


def line(n, text):
    return dict(line=n, text=text, date='2026-04-03T09:00:00Z')


def case(*rows, **fields):
    return dict(key='OPS-123', investigation=dict(dict(coverage='selected', thread=list(rows)), **fields))


class Discussion(unittest.TestCase):
    def test_rehearsal_labels_require_no_model_or_publication(self):
        with TemporaryDirectory() as tmp, patch('assistant_model._complete') as model:
            home = Path(tmp)
            desk.rehearsal(home, True)
            before = learning.dispatch(home, 'reader', False)
            ticket = next(t for t in before['tickets'] if t['key'] == 'OPS-143')
            out = discussion.analyze(ticket, CONFIG, 'zh')
            self.assertEqual(out['engine'], 'local')
            self.assertRegex(out['warning'], r'[\u3400-\u9fff]')
            for field in EMPTY:
                self.assertTrue(out[field])
                self.assertEqual(out[field], ticket['investigation'][field])
            self.assertEqual(before, learning.dispatch(home, 'reader', False))
            model.assert_not_called()

    def test_saved_chinese_comments_preserve_exact_source_and_dates(self):
        cfg = settings()
        cfg['jira']['include_comments'] = True
        messages = [dict(created='2026-12-01T09:00:00+0800', body='根因：组件在截止后才到达。'),
                    dict(created='2026-12-01T09:05:00+0800', body='已更新配置并修复报价。'),
                    dict(created='2026-12-01T09:06:00+0800', body='已验证合计金额一致。'),
                    dict(created='2026-12-01T09:07:00+0800', body='已验证错误金额。', isPrivate=True)]
        with TemporaryDirectory() as tmp:
            relay_core.sync(cfg, tmp, jira(issue(comment=dict(comments=messages))))
            ticket, = learning.dispatch(tmp, 'reader', False)['tickets']
            cause, fixed, verified = ticket['investigation']['thread']
            selection = dict(cause=[], resolution=['L'+str(fixed['line'])],
                             verification=['L'+str(verified['line'])])
            with patch('assistant_model._complete', return_value=selection) as model:
                out = discussion.analyze(ticket, CONFIG)
            self.assertEqual(out['cause'], [cause])
            self.assertEqual(out['resolution'], [fixed])
            self.assertEqual(out['verification'], [verified])
            self.assertEqual(out['assisted_fields'], ['resolution', 'verification'])
            self.assertEqual(verified['date'], '2026-12-01T01:06:00.000Z')
            context = model.call_args.args[2]
            self.assertNotIn('错误金额', str(context))
            self.assertNotIn(cause['text'], str(context))
            self.assertEqual(context['missing'], ['resolution', 'verification'])

    def test_local_only_leaves_unknown_empty_and_ignores_unsupported_claims(self):
        ticket = case(line(1, 'Root cause: Missing release mapping.'),
                      line(2, 'We reprocessed the quote.'), line(3, 'Verification: Pending'),
                      line(4, 'Resolution: We will refresh tomorrow.'))
        with patch('assistant_model._complete') as call:
            result = discussion.analyze(ticket, None)
            self.assertEqual(result['cause'], [ticket['investigation']['thread'][0]])
            self.assertEqual(result['resolution'], [])
            self.assertEqual(result['verification'], [])
            self.assertEqual(result['assisted_fields'], [])
            call.assert_not_called()

    def test_partial_import_is_explicit_and_disabled_skips_inference(self):
        with patch('assistant_model._complete') as call:
            for mode in ['disabled', 'empty', 'unrecognized']:
                result = discussion.analyze(case(line(2, 'Updated the mapping.'), coverage=mode), CONFIG)
                self.assertEqual(result['engine'], 'local')
                self.assertFalse(result['resolution'])
            call.assert_not_called()
        for flags in [dict(coverage='partial'), dict(pagination=dict(truncated=True))]:
            result = discussion.analyze(case(**flags), None)
            self.assertEqual(result['coverage'], 'partial')
            self.assertIn('part of', result['warning'])

    def test_loopback_input_contains_only_eligible_unlabeled_original_lines(self):
        row = line(12, 'We restored the previous rule.')
        source = case(line(1, 'Question: Is this correct?'), line(2, 'MY ERP pricer: Alex Tan'),
                      line(4, 'Maybe an error caused this.'), line(6, 'Scope: MY ERP'),
                      line(7, 'Resolution: Unknown'), line(8, 'Fixed using https://example.invalid/'),
                      line(9, 'Confirmed by person@example.invalid'), line(10, 'SELECT a FROM catalog.x'),
                      line(11, 'Verification: Pending.'), dict(row, author='Personal identifier'))
        source.update(summary='hidden summary', attachments=['not included'], handlers=['hidden person'],
                      evidence=[line(30, 'No standalone file evidence.')])
        localized = dict(source, original=source, investigation=dict(
            coverage='selected', thread=[line(12, 'Translated text')]))
        before = deepcopy(localized)
        with patch('assistant_model.HTTPConnection') as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            content = json.dumps(dict(EMPTY, resolution=['L12']))
            response.read.return_value = json.dumps(dict(choices=[dict(message=dict(content=content))])).encode()
            result = discussion.analyze(localized, CONFIG, 'zh')
            http.assert_called_once_with('127.0.0.1', CONFIG['port'], timeout=25)
            request = http.return_value.request
            request.assert_called_once()
            context = json.loads(json.loads(request.call_args.args[2])['messages'][1]['content'])
            self.assertEqual(context['excerpts'], [dict(id='L12', text=row['text'])])
            self.assertEqual(set(context), {'missing', 'excerpts'})
        self.assertEqual(result['engine'], 'model')
        self.assertEqual(result['resolution'], [row])
        self.assertEqual(before, localized)

    def test_no_model_text_or_unknown_duplicated_and_reassigned_ids(self):
        cause = line(1, 'Cause: The previous release was missing.')
        ticket = case(cause, line(4, 'We reprocessed the quote.'))
        for response in [
            None, {}, 'unstructured reply', dict(EMPTY, message='invented'),
            dict(EMPTY, resolution=['L77']), dict(EMPTY, resolution=['L1']),
            dict(EMPTY, cause=['L4']), dict(EMPTY, resolution=['L4','L4']),
            dict(EMPTY, resolution=['L4'], verification=['L4']),
            dict(EMPTY, resolution=['L4', 'invented']), dict(EMPTY, resolution=[dict(id='L4')]),
            dict(EMPTY, resolution='L4'), dict(EMPTY, resolution=[4])
        ]:
            with self.subTest(response=response), patch('assistant_model._complete', return_value=response):
                out = discussion.analyze(ticket, CONFIG)
                self.assertEqual(out['engine'], 'fallback')
                self.assertEqual(out['cause'], [cause])
                self.assertFalse(out['resolution'] or out['verification'] or out['assisted_fields'])
                self.assertNotIn('invented', str(out))

    def test_conflicting_line_numbers_never_reach_the_model(self):
        ticket = case(line(3, 'We restored the previous rule.'), line(3, 'The update failed.'),
                      line(True, 'We fixed it.'), line(-1, 'We verified the fix.'))
        with patch('assistant_model._complete') as call:
            self.assertEqual(discussion.analyze(ticket, CONFIG)['engine'], 'local')
            call.assert_not_called()

    def test_at_most_one_request_with_twelve_latest_eligible_lines(self):
        ticket = case(*(line(n, f'Verified batch {n}.') for n in range(1, 49)))
        with patch('assistant_model._complete', return_value=EMPTY) as call:
            result = discussion.analyze(ticket, CONFIG)
            call.assert_called_once()
            excerpts = call.call_args.args[2]['excerpts']
            self.assertEqual([r['id'] for r in excerpts], ['L'+str(n) for n in range(37,49)])
            self.assertEqual(result['engine'], 'model')
            self.assertEqual(result['assisted_fields'], [])
            self.assertIn('12', result['warning'])

    def test_desk_uses_only_current_selected_ticket_and_no_translation_request(self):
        cfg = settings()
        cfg['jira']['include_comments'] = True
        comments = dict(comments=[dict(body='We refreshed the quote.', created='2026-12-01T05:00:00Z')])
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / 'desk.json').write_text(json.dumps(dict(assistant=CONFIG, translation=CONFIG)))
            row = issue(comment=comments)
            relay_core.sync(cfg, home, jira(row, issue('OPS-999', description='Unrelated body.')))
            session = desk.Desk(home)
            result = session.call('state', {})
            current = next(t for t in result['tickets'] if t['key'] == row['key'])
            source, = current['investigation']['thread']
            reply = dict(EMPTY, resolution=['L'+str(source['line'])])
            with patch('assistant_model._complete', return_value=reply) as model, \
                    patch('localize.HTTPConnection') as translator:
                out = session.call('discussion', dict(key=row['key'], lang='zh', text='Fabricated text'))
                self.assertEqual(out['discussion']['resolution'], [source])
                self.assertEqual(model.call_args.args[2]['excerpts'],
                                 [dict(id='L'+str(source['line']), text=source['text'])])
                self.assertEqual(out['wiki'], [])
                relay_core.sync(cfg, home, jira())
                with self.assertRaises(ValueError):
                    session.call('discussion', dict(key=row['key']))
                translator.assert_not_called()
                model.assert_called_once()
