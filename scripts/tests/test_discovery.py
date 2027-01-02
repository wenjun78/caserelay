"""Exercise local cross-source search through real Desk actions and disposable evidence."""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import desk
import knowledge as kb
import procedures
import relay_core
from test_attachments import descriptor, MAIL
from test_jira_read import issue
from test_learning import closed
from test_sync import jira, settings


class DeskDiscovery(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.analyst = desk.Desk(self.home)
        self.reviewer = desk.Desk(self.home, senior=True)
        self.cfg = settings()
        (self.home / 'desk.json').write_text(json.dumps({
            'reviewers': [self.reviewer.actor], 'assistant': {'model': 'fictional', 'port': 8080},
            'translation': {'model': 'fictional', 'port': 8081}
        }), encoding='utf-8')
        for target in ('assistant_model.HTTPConnection', 'localize.HTTPConnection'):
            fake = patch(target)
            client = fake.start()
            self.addCleanup(fake.stop)
            self.addCleanup(client.assert_not_called)

    def sync(self, *items):
        return relay_core.sync(self.cfg, self.home, jira(*items))

    def find(self, query, lang='en', reviewer=False):
        result = (self.reviewer if reviewer else self.analyst).call('ask_all', dict(text=query, lang=lang))
        self.assertEqual(result['engine'], 'local')
        self.assertTrue(result['assistant_enabled'])
        if not reviewer:
            self.assertEqual(result['drafts'], [])
            self.assertEqual(result['log'], [])
        if lang == 'zh':
            self.assertRegex(result['answer'], r'[\u3400-\u9fff]')
        return result['results']

    def test_filename_and_excerpt_search_preserve_the_evidence_location(self):
        desk.rehearsal(self.home)
        for term, target, excerpt, lang in [
            ('release-note.eml', 'release-note.eml · Body line 1', '11:10', 'en'),
            ('component-costs.csv', 'component-costs.csv · Row 2', 'C-018', 'zh'),
            ('11:10', 'release-note.eml · Body line 1', 'Q-4821', 'en')
        ]:
            with self.subTest(query=term):
                rows = self.find(term, lang)
                self.assertTrue(any(r['kind'] == 'file' and r['key'] == 'OPS-143'
                                    and target in r['label'] and excerpt in r['snippet'] for r in rows))
        self.assertFalse(self.find('nonexistentworksheet'))
        self.assertFalse(self.find('甲乙丙丁戊己', 'zh'))

    def test_explicit_filename_filters_restrict_file_hits_even_with_a_ticket_key(self):
        desk.rehearsal(self.home)
        results = self.find('OPS-143 component-costs.csv')
        files = [hit for hit in results if hit['kind'] == 'file']
        self.assertTrue(files)
        self.assertTrue(all('component-costs.csv' in hit['label'] for hit in files))
        for q in ('OPS-143 nosuchfile.xls', 'OPS-144 component-costs.csv'):
            self.assertFalse(any(hit['kind'] == 'file' for hit in self.find(q)))

    def test_business_identifier_not_confused_with_a_ticket_key(self):
        desk.rehearsal(self.home)
        hits = self.find('Q-4821')
        self.assertEqual({r['key'] for r in hits if r['kind'] == 'ticket'}, {'OPS-143', 'OPS-144'})
        self.assertTrue(any(r['kind'] == 'file' and 'Q-4821' in r['snippet'] for r in hits))
        self.assertFalse(self.find('OPS-99999'))
        self.assertEqual({r['key'] for r in self.find('ops-143') if r['kind'] in ('ticket','file')}, {'OPS-143'})

    def test_pricers_stay_in_requested_market_and_system(self):
        desk.rehearsal(self.home)
        for q, name, lang in [
            ('List ERP pricers in India', 'Anika Rao', 'en'), ('印度 ERP 定价人', 'Anika Rao', 'zh'),
            ('MY ERP pricer', 'Yuna Lim', 'en'), ('马来西亚 ERP 定价人', 'Yuna Lim', 'zh')
        ]:
            with self.subTest(q=q):
                hits = self.find(q, lang)
                self.assertTrue(hits)
                for hit in hits:
                    self.assertEqual(hit['kind'], 'contact')
                    self.assertIn(name, hit['snippet'])
                    self.assertTrue(hit['date'] and hit['keys'])
        for wrong in ('JP ERP pricer', 'India CRM pricer', '新加坡 ERP 定价人',
                      'List all ERP pricers in Iceland'):
            self.assertFalse(self.find(wrong))

    def test_pricing_contact_aliases_find_only_pricer_evidence(self):
        self.sync(issue(description='MY ERP system owner: Alan Li\nMY ERP pricer: Tara Lam'))
        for phrase in ('pricing contact', 'pricing owner'):
            with self.subTest(phrase=phrase):
                hit, = self.find(phrase)
                self.assertEqual(hit['kind'], 'contact')
                self.assertIn('Tara Lam', hit['snippet'])

    def test_system_cost_and_price_contacts_are_distinct(self):
        self.sync(issue(description='MY ERP cost owner: Mira Lake\nSG ERP cost owner: James Taylor\n'
                       'MY ERP pricer: Tara Lam\nMY ERP system owner: Alan Li'))
        for q, name, lang in [
            ('MY ERP cost owner', 'Mira Lake', 'en'),
            ('新加坡 ERP 成本负责人', 'James Taylor', 'zh'),
            ('MY ERP system owner', 'Alan Li', 'en'),
            ('MY ERP pricer', 'Tara Lam', 'en'),
        ]:
            with self.subTest(q=q):
                rows = self.find(q, lang)
                self.assertTrue(rows)
                self.assertTrue(all(r['kind'] == 'contact' and name in r['snippet'] for r in rows))

    def test_approved_reference_sql_is_masked_located_and_removed_on_refresh(self):
        seed = self.home / 'reviewed.html'
        self.cfg['reviewed_seed'] = str(seed)
        cards = kb.from_source('OPS-123-release.sql', 'file',
                               "USE sample_warehouse;\nSELECT r.batch FROM catalog.manifest r "
                               "WHERE r.sku = 'UNAPPROVEDVALUE';", '2026-03-30', sqlfile=True)
        kb.write_index(cards, seed, False)
        self.sync(issue())
        for q, lang in [('SQL catalog.manifest', 'en'), ('表名 catalog.manifest', 'zh'),
                        ('database sample_warehouse', 'en'), ('OPS-123 查询语句', 'zh'),
                        ('查询语句', 'zh')]:
            with self.subTest(q=q):
                hit, = self.find(q, lang)
                self.assertEqual(hit['kind'], 'query')
                self.assertEqual(hit['location'], 'OPS-123-release.sql · L2')
                self.assertEqual(hit['keys'], ['OPS-123'])
                self.assertEqual(hit['db'], 'sample_warehouse')
                self.assertEqual(hit['tables'], ['catalog.manifest'])
                self.assertIn('catalog.manifest', hit['sql'])
                self.assertIn('?', hit['sql'])
                self.assertNotIn('UNAPPROVEDVALUE', str(hit))
                self.assertTrue(hit['warning'])
        self.assertFalse(self.find('OPS-99999 SQL catalog.manifest'))
        # A separately authorized reference may remain, but a removed issue is no longer clickable.
        self.sync()
        hit, = self.find('SQL catalog.manifest')
        self.assertEqual(hit['keys'], [])
        kb.write_index([], seed, True)
        self.sync()
        self.assertFalse(self.find('SQL catalog.manifest'))

    def test_wiki_requires_application_and_follows_the_live_snapshot(self):
        self.sync(closed())
        state = self.reviewer.call('state', {})
        draft, = state['drafts']
        state = self.reviewer.call('edit', dict(key=draft['key'], rev=draft['rev'],
                                   text=draft['text']+'\nInstruction: Check the cobaltmanifest.'))
        for action in ('approve', 'apply'):
            for reviewer in (False, True):
                self.assertFalse(self.find('cobaltmanifest', reviewer=reviewer))
            state = self.reviewer.call(action, dict(key=draft['key'], rev=state['drafts'][0]['rev'],
                                                  reason='Verified the assembly breakdown.'))
        article, = self.find('cobaltmanifest')
        self.assertEqual((article['kind'], article['key'], article['version']),
                         ('wiki', draft['key'], state['wiki'][0]['version']))
        self.sync(issue(draft['key']))
        self.assertFalse(self.find('cobaltmanifest'))
        self.sync()
        self.assertFalse(self.find(draft['key']))

    def test_procedures_exclude_drafts_retired_and_expired_content(self):
        self.sync(issue())
        today = procedures.today()
        state = self.reviewer.call('procedure_save', dict(
            title='Glacierroute check', scope='MY ERP', check='Review the release checklist.',
            exception='Escalate missing releases.', owner='Catalog team', reference='Published handbook',
            expires=(today + timedelta(days=5)).isoformat(), independent=True, reason='Reviewed the handbook.'))
        for action in ('procedure_approve', 'procedure_apply'):
            for reviewer in (False, True):
                self.assertFalse(self.find('glacierroute', reviewer=reviewer))
            item, = state['procedures']
            state = self.reviewer.call(action, dict(id=item['id'], rev=item['rev'],
                                                  confirmed=True, reason='Matches the handbook.'))
        proc, = self.find('glacierroute')
        self.assertEqual((proc['kind'], proc['id']), ('procedure', item['id']))
        with patch('procedures.today', return_value=today + timedelta(days=5)):
            self.assertFalse(self.find('glacierroute'))
            self.assertFalse(self.find('glacierroute', reviewer=True))
        item, = state['procedures']
        self.reviewer.call('procedure_retire', dict(id=item['id'], rev=item['rev'], confirmed=True,
                                                   reason='Superseded by the new handbook.'))
        self.assertFalse(self.find('glacierroute'))

    def test_withdrawn_attachment_and_pricer_disappear_from_fresh_search(self):
        self.cfg['jira']['include_attachments'] = True
        source = issue(description='MY ERP pricer: Yuna Lim',
                       attachment=[descriptor(44, 'release-note.eml', MAIL)])
        get = jira(source)
        get.read_attachment = lambda entry: MAIL
        relay_core.sync(self.cfg, self.home, get)
        message, = self.find('release-note.eml')
        self.assertIn('assembly total', message['snippet'])
        for private in ('Hidden topic', 'person@example.invalid', 'not-to-store', 'UniqueSignature'):
            self.assertNotIn(private, str(message))
        self.assertTrue(self.find('MY ERP pricer'))
        self.sync()
        for q in ('release-note.eml', 'MY ERP pricer', 'OPS-123'):
            self.assertFalse(self.find(q))
