"""Synthetic WSGI policy and workflow checks. No web server or real identities."""
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desk
import team


HOST = 'support.example.invalid'
ORIGIN = 'https://' + HOST


class TeamDesk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / 'team.json'
        self.policy = self.home / 'desk.json'
        self.policy.write_text('{"reviewers":["lead"], "agents":["bridge"]}', encoding='utf-8')
        self.grants = {user: dict(home=str(self.home), role=role) for user, role in
                       [('riley', 'analyst'), ('lee', 'analyst'), ('lead', 'reviewer')]}
        self.configure()
        desk.rehearsal(self.home, resolved=True)
        self.app = self.start()

    def configure(self, **kwargs):
        cfg = dict(origin=ORIGIN, members=self.grants)
        self.path.write_text(json.dumps(dict(cfg, **kwargs)), encoding='utf-8')

    def start(self):
        # Fixed fixture page bindings maintain a deterministic in-memory WSGI contract.
        with patch.object(team.secrets, 'token_urlsafe', side_effect=['page-' + u for u in self.grants]):
            return team.application(self.path)

    def call(self, user='riley', *, action='state', payload=None, status=200, page=False, **extra):
        raw = json.dumps(dict(action=action, payload=payload if payload is not None else {})).encode()
        env = {'wsgi.url_scheme': 'https', 'HTTP_HOST': HOST, 'HTTP_ORIGIN': ORIGIN,
               'REQUEST_METHOD': 'GET' if page else 'POST', 'PATH_INFO': '/' if page else '/api',
               'REMOTE_USER': user, 'HTTP_X_DESK': 'page-' + user, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': BytesIO(raw)}
        env.update(extra)
        resp = []
        data = b''.join(self.app(env, lambda code, headers: resp.append((code, dict(headers)))))
        (code, headers), = resp
        self.assertEqual(int(code.split()[0]), status, (action, code, data[:100]))
        self.assertIn('no-store', headers['Cache-Control'])
        self.assertEqual(int(headers['Content-Length']), len(data))
        if page and status == 200:
            self.assertIn('text/html', headers['Content-Type'])
            return data.decode()
        self.assertIn('application/json', headers['Content-Type'])
        result = json.loads(data)
        if status >= 400:
            self.assertEqual(list(result), ['error'])
        return result

    def test_html_is_bound_to_the_gateway_account(self):
        page = self.call(page=True)
        self.assertIn("'X-Desk':'page-riley'", page)
        self.assertNotIn('/*CASERELAY_ADAPTER*/', page)
        self.assertNotIn('__PAGE_BINDING__', page)
        self.assertNotIn('page-lead', page)
        self.assertNotIn('sessionStorage.getItem(\'desk\')', page)
        state = self.call()
        self.assertFalse(state['demo'])
        self.assertFalse(state['reviewer'])
        self.assertEqual(state['actor'], 'riley')
        self.assertEqual(state['drafts'], [])
        self.assertEqual(state['log'], [])
        self.assertEqual(self.call(action='pulse')['marker'], state['marker'])

    def test_gateway_identity_and_origin_required(self):
        for field, value in [('REMOTE_USER', ''), ('REMOTE_USER', 'unknown'),
                             ('HTTP_HOST', 'another.example.invalid'), ('wsgi.url_scheme', 'http')]:
            self.call(page=True, status=403, **{field: value})
        for field, value in [('HTTP_ORIGIN', ''), ('HTTP_X_DESK', ''), ('CONTENT_TYPE', 'text/plain'),
                             ('PATH_INFO', '/other'), ('REQUEST_METHOD', 'GET')]:
            self.call(status=403, **{field: value})

    def test_requests_require_valid_json_envelopes(self):
        self.call(status=400, CONTENT_LENGTH='0')
        self.call(status=400, CONTENT_LENGTH='48001')
        self.call(status=400, CONTENT_LENGTH='invalid')
        self.call(status=400, CONTENT_LENGTH='10', **{'wsgi.input': BytesIO(b'{}')})
        self.call(status=400, payload=[])
        self.call(status=400, action=1)

    def test_roles_and_private_feedback(self):
        self.call(action='submit_item', payload=dict(category='article', key='OPS-143',
                                                      text='Verify the local release date.'))
        self.assertEqual(self.call('lee')['submissions'], [])
        review = self.call('lead', payload={'replay_key': 'OPS-143'})
        self.assertTrue(review['reviewer'])
        self.assertTrue(review['replay']['rows'])
        item = review['submissions'][0]
        self.assertEqual(item['actor'], 'riley')
        response = dict(id=item['id'], rev=item['rev'], status='planned', reason='Verify in the test case.')
        self.call(action='respond_item', payload=response, status=409)
        self.call('lead', action='respond_item', payload=response)
        self.assertEqual(self.call()['submissions'][0]['status'], 'planned')
        self.assertEqual(self.call('lee')['submissions'], [])

    def test_publication_requires_two_reviewer_actions(self):
        def change(action, rev, user='lead', status=200):
            return self.call(user, action=action, payload=dict(key='OPS-143', rev=rev,
                             reason='Release log and totals checked.'), status=status)

        def revision(state):
            return next(d['rev'] for d in state['drafts'] if d['key'] == 'OPS-143')

        rev = revision(self.call('lead'))
        change('approve', rev, 'riley', 409)
        approved = change('approve', rev)
        self.assertEqual(self.call()['wiki'], [])
        change('apply', rev, status=409)
        change('apply', revision(approved))
        self.assertEqual(self.call()['wiki'][0]['key'], 'OPS-143')

    def test_membership_separates_profiles(self):
        other = self.home / 'other'
        other.mkdir()
        desk.rehearsal(other)
        self.grants['lee']['home'] = str(other)
        self.configure()
        self.app = self.start()

        def status(user):
            return next(t['status'] for t in self.call(user)['tickets'] if t['key'] == 'OPS-143')

        self.assertEqual(status('riley'), 'resolved')
        self.assertEqual(status('lee'), 'open')

    def test_policy_and_grant_changes_take_effect_on_next_request(self):
        self.policy.write_text('{"reviewers":[], "agents":["riley"]}', encoding='utf-8')
        self.call('lead', status=403)
        self.call('riley', status=403)
        self.call('lee')
        self.configure(members={})
        self.call('lee', status=403)

    def test_explicit_roles_and_valid_configuration(self):
        with self.assertRaises(ValueError):
            team.application('team.json')
        for origin in ('http://' + HOST, ORIGIN + '/', ORIGIN + ':bad', ORIGIN + '/desk'):
            self.configure(origin=origin)
            with self.assertRaises(ValueError, msg=origin):
                team.application(self.path)
        for user, role in [('bridge', 'analyst'), ('riley', 'reviewer'), ('riley', 'administrator')]:
            self.configure(members={user: dict(home=str(self.home), role=role)})
            with self.assertRaises(ValueError):
                team.application(self.path)
        for bad in ('{}', '{"origin": "https://example.invalid", "members": []}',
                    '{"origin": "https://example.invalid", "members": {}, "members": {}}',
                    '{"origin": "https://example.invalid", "members": {"lead": {}}}'):
            self.path.write_text(bad, encoding='utf-8')
            with self.assertRaises(ValueError):
                team.application(self.path)


if __name__ == '__main__':
    unittest.main()
