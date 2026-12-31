"""Exercise the private desktop protocol and reviewer workflow on fictional issues."""
from contextlib import closing, contextmanager
import errno
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import desk

KEY = 'OPS-143'
OPEN = 'OPS-144'


def draft(state):
    return next(d for d in state['drafts'] if d['key'] == KEY)


def ticket(state):
    return next(t for t in state['tickets'] if t['key'] == OPEN)


class DeskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.policy = self.home/'desk.json'
        self.policy.write_text(json.dumps(dict(reviewers=['senior'], agents=['agent'])),
                               encoding='utf-8')
        account = patch.object(desk.review, 'account', return_value='senior')
        self.account = account.start()
        self.addCleanup(account.stop)
        self.senior = desk.Desk(self.home, senior=True)
        self.analyst = desk.Desk(self.home)
        desk.rehearsal(self.home, resolved=True)

    @contextmanager
    def serving(self, instance):
        """Exercise the same adapter contract as the browser, without a proxy."""
        try:
            server, link = desk.make_server(instance)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EPERM, errno.EADDRNOTAVAIL,
                             errno.EAFNOSUPPORT, errno.ENETUNREACH):
                self.skipTest('This environment does not support loopback listeners.')
            raise
        origin, token = link.split('/#')
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        try:
            with closing(HTTPConnection(*server.server_address, timeout=5)) as conn:
                conn.request('GET', '/')
                res = conn.getresponse()
                self.assertEqual(res.status, 200)
                html = res.read().decode()
                self.assertIn(desk.ADAPTER, html)
                self.assertNotIn('/*CASERELAY_ADAPTER*/', html)

            def api(action='state', expected=200, **payload):
                data = json.dumps(dict(action=action, payload=payload))
                headers = {'Origin': origin, 'Content-Type': 'application/json', 'X-Desk': token}
                with closing(HTTPConnection(*server.server_address, timeout=5)) as conn:
                    conn.request('POST', '/api', data, headers)
                    response = conn.getresponse()
                    result = json.loads(response.read())
                    self.assertEqual(response.status, expected, (action, result.get('error')))
                    return result
            yield api
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_live_resolution_review_and_persistence(self):
        desk.rehearsal(self.home)
        with self.serving(desk.Desk(self.home, True, True)) as api:
            case = ticket(api())
            self.assertIn(KEY, [d['key'] for d in case['duplicates']])
            self.assertIn('Mei Lin', api('ask', key=OPEN, text='Who handled these?')['answer'])
            first = draft(api('resolve', key=KEY))
            self.assertEqual(first['status'], 'pending')
            note = draft(api('feedback', key=KEY, rev=first['rev'], text='Which evidence supports this?'))
            self.assertEqual(first['text'], note['text'])
            self.assertEqual(note['messages'][-1]['role'], 'agent')
            revised = draft(api('revise', key=KEY, rev=note['rev'], text='Add: Confirm the approved BOM.'))
            self.assertIn('Confirm the approved BOM.', revised['text'])
            text = revised['text'] + '\nVerification: Record the exact component configuration.'
            edit = draft(api('edit', key=KEY, rev=revised['rev'], text=text))
            api('approve', 409, key=KEY, rev=first['rev'], reason='Obsolete draft')
            api('apply', 409, key=KEY, rev=edit['rev'], reason='Still pending')
            ok = draft(api('approve', key=KEY, rev=edit['rev'], reason='Compared sources'))
            self.assertEqual(ok['status'], 'approved')
            self.assertEqual(api()['wiki'], [])
            applied = draft(api('apply', key=KEY, rev=ok['rev'], reason='Confirmed wording'))
            self.assertEqual(applied['status'], 'applied')

        with self.serving(self.analyst) as api:
            state = api()
            self.assertFalse(state['reviewer'])
            self.assertFalse(state['drafts'] or state['log'])
            self.assertNotIn('Which evidence supports this?', str(state))
            self.assertEqual(state['wiki'][0]['text'], text)
            self.assertEqual(ticket(state)['guidance'][0]['text'], text)
            self.assertIn(KEY, api('ask', key=OPEN, text='应该核实什么？', lang='zh')['answer'])
        persisted = self.senior.call('state', {})
        self.assertEqual(draft(persisted), applied)
        self.assertEqual(persisted['log'][0]['event'], 'apply')

    def test_read_only_default_even_for_registered_senior(self):
        pending = draft(self.senior.call('state', {}))
        with self.serving(self.analyst) as api:
            for action in ('edit', 'approve', 'apply', 'feedback', 'assign', 'resolve'):
                with self.subTest(action=action):
                    api(action, 409, key=KEY, rev=pending['rev'], text='Change', reason='Review')
            self.assertFalse(api()['wiki'])
        self.assertEqual(pending, draft(self.senior.call('state', {})))

    def test_review_requires_current_registration(self):
        self.assertTrue(self.senior.call('state', {})['reviewer'])
        self.policy.unlink()
        with self.assertRaises(ValueError):
            self.senior.call('state', {})
        self.assertFalse(self.analyst.call('state', {})['reviewer'])

    def test_distinct_accounts_and_roles(self):
        self.account.return_value = 'agent'
        with self.assertRaises(ValueError):
            desk.Desk(self.home, senior=True).call('state', {})
        self.policy.write_text('{"reviewers":["agent"],"agents":["agent"]}', encoding='utf-8')
        with self.assertRaises(ValueError):
            desk.policy(self.home)

    def test_private_bridge_requires_agent_registration(self):
        self.assertNotIn('proposal', desk.bridge(self.home, KEY, 'brief'))
        for mode in ('feedback', 'respond', 'suggest'):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, 'agent'):
                desk.bridge(self.home, KEY, mode, text='Comment', rev=1)

    def test_agent_can_discuss_and_revise_but_cannot_keep_approval(self):
        initial = draft(self.senior.call('state', {}))
        question = 'What verifies the bundled cost?'
        self.senior.call('feedback', dict(key=KEY, rev=initial['rev'], text=question))
        self.account.return_value = 'agent'
        note = desk.bridge(self.home, KEY, 'feedback')['proposal']
        self.assertIn(question, [m['text'] for m in note['messages']])
        answer = 'Compare the parent line to the bill of materials.'
        reply = desk.bridge(self.home, KEY, 'respond', answer, note['rev'])['proposal']
        self.assertEqual(reply['text'], initial['text'])
        self.assertEqual(reply['messages'][-1]['text'], answer)
        approved = draft(self.senior.call('approve', dict(key=KEY, rev=reply['rev'],
                                                         reason='Checked evidence')))
        text = approved['text'] + '\nVerification: Compare the parent line to the BOM.'
        with self.assertRaises(ValueError):
            desk.bridge(self.home, KEY, 'suggest', text, reply['rev'])
        proposal = desk.bridge(self.home, KEY, 'suggest', text, approved['rev'])['proposal']
        self.assertEqual(proposal['text'], text)
        self.assertEqual(proposal['status'], 'pending')
        with self.assertRaises(ValueError):
            self.senior.call('apply', dict(key=KEY, rev=proposal['rev'], reason='Outdated approval'))
        self.assertFalse(self.analyst.call('state', {})['wiki'])

    def test_inbox_is_scoped_to_actionable_proposals(self):
        with self.assertRaises(ValueError):
            desk.bridge(self.home,'','inbox')
        d=draft(self.senior.call('state', {}))
        self.account.return_value='agent'
        queue=desk.bridge(self.home,'','inbox')
        self.assertIn(KEY,[entry['key'] for entry in queue])
        self.assertNotIn('text',str(queue))
        self.senior.call('approve',dict(key=KEY,rev=d['rev'],reason='Compared source.'))
        self.assertNotIn(KEY,[entry['key'] for entry in desk.bridge(self.home,'','inbox')])
