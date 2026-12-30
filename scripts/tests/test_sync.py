"""Synthetic Jira refreshes with real parsers and a temporary private store."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from test_jira_read import config, issue
import caserelay
import knowledge as kb
import relay_api as api
import relay_core as core


def jira(*items):
    return Mock(return_value={'issues': list(items), 'startAt': 0, 'total': len(items)})


def settings():
    return dict(profile='test', interval_minutes=15, jira=config(kind='datacenter', auth='managed'))


class Sync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.file = self.home / 'CaseRelay.html'
        self.cfg = settings()
        self.resolved = issue('OPS-100', summary='ERP cost missing after import',
                              description='SG quote missing one component cost after import. Check release.',
                              created='2026-11-05T05:00:00Z', updated='2026-11-06T05:00:00Z',
                              status={'statusCategory': {'key': 'done'}})
        self.new = issue('OPS-143', summary='ERP cost missing after import',
                         description='MY quote missing one component cost after import. Check release.')

    def cycle(self, *items):
        return core.sync(self.cfg, self.home, jira(*items))

    def view(self):
        return kb.load_index(self.file)

    def test_iterations(self):
        self.assertEqual(self.cycle(self.resolved)['new'], 1)
        s = self.cycle(self.resolved, self.new)
        self.assertEqual((s['new'], s['revised'], s['removed']), (1, 0, 0))
        view = self.view()
        self.assertEqual(view[0]['source'], 'OPS-143')
        self.assertEqual(len(view[0]['suggestions']), 1)
        matched = view[0]['suggestions'][0]['card']
        self.assertEqual(next(x for x in view if x['id'] == matched)['source'], 'OPS-100')
        self.assertIn('MY', str(view[0]['suggestions']))
        same = self.cycle(self.resolved, self.new)
        self.assertEqual([same[k] for k in ['new', 'revised', 'removed']], [0, 0, 0])
        self.assertEqual(view, self.view())
        self.new['fields']['description'] = 'Check the bundled cost and component mapping.'
        self.assertEqual(self.cycle(self.resolved, self.new)['revised'], 1)
        self.assertEqual(self.view()[0]['previous'], {'suggestions': [{'card': matched}]})
        self.assertNotIn('SG quote', (self.home / core.DATABASE).read_bytes().decode('ascii', 'ignore'))
        self.assertEqual(self.cycle(self.new)['removed'], 1)
        self.assertEqual(self.view()[0]['suggestions'], [])
        self.assertNotIn('OPS-100', self.file.read_text())
        self.assertEqual(self.cycle()['cards'], 0)

    def test_removed_issue_excluded_when_target_changes(self):
        self.cycle(self.resolved, self.new)
        self.new['fields']['description'] = 'Another release.'
        self.cycle(self.new)
        self.assertNotIn('previous', self.view()[0])
        self.assertNotIn('OPS-100', self.file.read_text())

    def test_extraction_and_redaction(self):
        self.new['fields']['description'] = (
            "ERP cost owner for MY: Mei Lin\nVerification: Check the parent mapping.\n"
            "SELECT * FROM demo.inventory WHERE id = 'DEMO-WORKSHOP-ONE';\npassword=badpass")
        self.cycle(self.new)
        self.assertTrue(any(x.get('role') == 'cost' for x in self.view()))
        self.assertTrue(any('demo.inventory' in x['tables'] for x in self.view()))
        for item in ('badpass', 'DEMO-WORKSHOP-ONE'):
            self.assertNotIn(item, self.file.read_text())
        self.new['fields']['description'] = 'New finding'
        self.cycle(self.new)
        self.assertNotIn('Mei Lin', self.file.read_text())
        self.assertNotIn('demo.inventory', self.file.read_text())

    def test_no_partial_commit(self):
        self.cycle(self.resolved)
        old = self.file.read_bytes()
        for broken in [Mock(side_effect=api.RequestError('Jira', 429)), Mock(return_value={'issues': [self.new]})]:
            with self.assertRaises((api.RequestError, ValueError)):
                core.sync(self.cfg, self.home, broken)
            self.assertEqual(old, self.file.read_bytes())
        with patch('knowledge.write_index', side_effect=OSError('full disk')):
            with self.assertRaises(OSError):
                self.cycle(self.new)
        self.assertEqual(old, self.file.read_bytes())
        self.assertEqual(self.cycle(self.resolved)['new'], 0)

    def test_scope_change(self):
        self.cycle(self.resolved)
        self.cfg['jira']['projects'] = ['DEV']
        get = Mock()
        with self.assertRaisesRegex(ValueError, 'fresh restricted'):
            core.sync(self.cfg, self.home, get)
        get.assert_not_called()

    def test_reviewed_seed(self):
        ref = self.home / 'ref.html'
        kb.write_index([kb.card('note', 'Component cost missing on quote', 'ERP release import cutoff',
                                 'OLD-113.md', 'file', 1, '2025-10-01', 'ERP', 'MY',
                                 ['OLD-113'], basis='reported')], ref, False)
        self.cfg['reviewed_seed'] = str(ref)
        self.cycle(self.new)
        self.assertEqual(self.view()[0]['suggestions'][0]['status'], 'reference')
        self.assertEqual(self.cycle()['cards'], 1)

    def test_legacy_state_and_exports_rejected(self):
        (self.home / 'relay.sqlite3').write_bytes(b'legacy')
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertEqual((self.home / 'relay.sqlite3').read_bytes(), b'legacy')
        with self.assertRaises(ValueError):
            caserelay.check(dict(self.cfg, seed='unreviewed'))
        ref = self.home / 'ref.html'
        kb.write_index([core.summarize(next(iter(core.jira_read.snapshot(
            self.cfg['jira'], jira(self.new)))))['focus']], ref, False)
        with self.assertRaises(ValueError):
            core.reviewed_seed(ref)

    def test_newer_correction_not_treated_as_prior(self):
        self.resolved['fields']['updated'] = '2026-12-12T10:00:00Z'
        self.cycle(self.resolved, self.new)
        self.assertEqual(self.view()[0]['suggestions'], [])

    def test_watch(self):
        (self.home / 'config.json').write_text(json.dumps(self.cfg))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                patch('caserelay.sync', side_effect=[api.RequestError('Jira', 429, 1200), {}]) as call, \
                patch('caserelay.time.sleep', side_effect=[None, KeyboardInterrupt]) as sleep:
            with self.assertRaises(KeyboardInterrupt):
                caserelay.run(self.home, True)
            self.assertEqual(call.call_count, 2)
            self.assertEqual([t.args[0] for t in sleep.call_args_list], [1200, 900])

    def test_setup_offline(self):
        cloud = '12345678-aaaa-4000-9000-bbbbbbbbbbbb'
        with patch('builtins.input', side_effect=['demo', 'cloud', cloud, 'OPS', '30', '']), \
                patch('caserelay.client') as client, contextlib.redirect_stdout(io.StringIO()):
            caserelay.setup(self.home)
        client.assert_not_called()
        cfg = json.loads((self.home / 'config.json').read_text())
        caserelay.check(cfg)
        self.assertEqual(set(cfg), {'profile', 'jira', 'interval_minutes'})
        self.assertNotIn('token', json.dumps(cfg))
        self.assertFalse(self.file.exists())


class Access(unittest.TestCase):
    def test_restricted(self):
        fake, auth = Mock(), Mock(return_value='mock')
        client = api.client(auth, settings()['jira'], opener=fake)
        with self.assertRaises(ValueError):
            client('https://tracker.example.test/other')
        auth.assert_not_called()
        fake.open.assert_not_called()

    def test_get(self):
        fake = Mock()
        j = settings()['jira']
        url = j['base_url'].rstrip('/') + '/rest/api/2/search'
        response = Mock(status=200)
        response.geturl.return_value = url
        response.read.return_value = b'{"issues":[]}'
        fake.open.return_value = contextlib.nullcontext(response)
        get = api.client(lambda: 'mock', j, opener=fake)
        self.assertEqual(get(url), {'issues': []})
        req = fake.open.call_args.args[0]
        self.assertEqual(req.get_method(), 'GET')

    def test_error(self):
        fake = Mock()
        j = settings()['jira']
        url = j['base_url'].rstrip('/') + '/rest/api/2/search'
        fake.open.side_effect = HTTPError(url, 429, 'reason', {'Retry-After': '50'}, io.BytesIO(b'private'))
        with self.assertRaises(api.RequestError) as cause:
            api.client(lambda: 'mock', j, opener=fake)(url)
        self.assertEqual((cause.exception.status, cause.exception.retry), (429, 50))
        self.assertNotIn('private', str(cause.exception))

    def test_offline_check(self):
        cfg = settings()
        caserelay.check(cfg)
        with self.assertRaises(ValueError):
            caserelay.check(dict(cfg, token='bad'))
        cfg['jira']['kind'] = 'cloud'
        with self.assertRaises(ValueError):
            caserelay.check(cfg)


class Replay(unittest.TestCase):
    def test_revision_changes_top_match(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            path = Path(d) / 'replay.html'
            caserelay.demo(path)
            view = kb.load_index(path)
        by_id = {x['id']: x['source'] for x in view}
        top, = [c for c in view if c.get('received') and c['basis'] == 'open']
        self.assertEqual(top['source'], 'OPS-143')
        self.assertEqual(by_id[top['previous']['suggestions'][0]['card']], 'OPS-104')
        self.assertEqual(by_id[top['suggestions'][0]['card']], 'OPS-125')
        self.assertEqual(top['stage'], 1)
        self.assertEqual(len(top['suggestions']), 2)

    def test_unexpected_private_output(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'example.html'
            path.write_text('my own document')
            self.assertRaises(ValueError, kb.write_index, [], path, True)
            self.assertEqual(path.read_text(), 'my own document')
