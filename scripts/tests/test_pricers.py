"""Only named, current-snapshot Jira evidence can inform the pricer lookup."""
import unittest

import knowledge as kb
import pricers
import relay_core


def cards(text, key='OPS-101', day='2026-05-10', title='Quote issue'):
    row = dict(id='jira:'+key, source=key, title=title, tickets=[key], status='open',
               text=text, updated=day+'T00:00:00Z', when=day+'T00:00:00Z')
    packet = relay_core.summarize(row)
    return [packet['focus'], *packet['evidence']]


class PricersTests(unittest.TestCase):
    def test_line_provenance_and_distinct_ticket_count(self):
        a = cards('Scope: MY ERP\nMY ERP pricer: Mei Lin\nMY ERP pricer: Mei Lin')
        b = cards('Malaysia ERP pricer: Mei Lin', 'OPS-103', '2026-05-11')
        row, = pricers.directory(kb.arrange(a+b+a))
        self.assertEqual((row['count'], len(row['sources'])), (2, 3))
        self.assertEqual((row['last_date'], row['status']), ('2026-05-11', 'reported'))
        self.assertEqual(row['sources'][0], dict(key='OPS-103', line=1, date='2026-05-11',
                                                text='Malaysia ERP pricer: Mei Lin'))
        self.assertEqual([row], pricers.directory(reversed(b+a)))

    def test_no_handler_inference_or_seed_import(self):
        example = cards('MY ERP cost owner: Mei Lin\nMY ERP owner: Alex Tan')
        example[0]['handlers'] = [dict(name='Pat Lee', count=75)]
        example[0]['handler'] = 'Yun Lee'
        example += kb.from_source('README.txt', 'file', 'MY ERP pricer: Pat Lee')
        self.assertEqual(pricers.directory(example), [])

    def test_no_embedded_addresses_or_speculation(self):
        examples = ('MY ERP pricer: Mei Lin <mei@example.invalid>', 'MY ERP pricer: TBD',
                    'MY ERP pricer: Finance Team', 'MY ERP pricer: Mei Lin?', 'MY pricer: [address omitted]',
                    'MY ERP pricer: Mei Lin; password=test', 'I might be the MY ERP pricer',
                    'XY pricer: Alex Tan https://example.invalid', 'MY XYZ pricer: Alex Tan @alex',
                    'MY ERP pricer: Alex Tan; contact administrator',
                    'MY SG ERP pricer: Mei Lin', 'MY ERP CRM pricer: Mei Lin')
        for line in examples:
            with self.subTest(line=line):
                self.assertEqual(pricers.directory(cards(line)), [])

    def test_conflict_withdrawal_renewal_and_referral(self):
        original = cards('MY ERP pricer: Mei Lin\nMY ERP pricer: Alex Tan')
        conflict = pricers.directory(original)
        self.assertEqual([x['status'] for x in conflict], ['verify', 'verify'])
        removed = cards('Mei Lin is no longer the Malaysia ERP pricer.', 'OPS-102', '2026-05-11')
        referred = cards('Please contact Sam Lee for MY ERP pricing.', 'OPS-103', '2026-05-12')
        rows = pricers.directory(original+removed+referred)
        self.assertEqual({x['name']:x['status'] for x in rows},
                         {'Mei Lin':'former', 'Alex Tan':'reported', 'Sam Lee':'referral'})
        later = cards('MY ERP pricer: Mei Lin', 'OPS-104', '2026-05-14')
        self.assertEqual(pricers.directory(removed+later)[0]['status'], 'reported')
        self.assertIn('former', pricers.answer(rows, 'list pricers', 'en'))
        self.assertIn('仅转介', pricers.answer(rows, '列出所有定价人', 'zh'))

    def test_unknown_scope_or_undated_withdrawal(self):
        partial = cards('India pricer: Arun Rao')
        self.assertEqual(pricers.directory(partial)[0]['status'], 'verify')
        former = kb.from_source('OPS-102', 'Jira issue', 'Mei Lin is no longer the MY ERP pricer.')
        explicit = cards('MY ERP pricer: Mei Lin')
        self.assertEqual(pricers.directory(explicit+former)[0]['status'], 'former')
        broad = cards('Mei Lin is no longer the ERP pricer.', 'OPS-103')
        self.assertEqual(pricers.directory(explicit+broad)[0]['status'], 'verify')

    def test_custom_system_and_chinese_markets(self):
        example = cards('MY XYZ pricer: Mei Lin\n印度 ERP 定价负责人：陈明\n请联系王伟处理中国 ERP 定价')
        rows = pricers.directory(example)
        self.assertEqual({(r['system'], r['market'], r['name']) for r in rows},
                         {('ERP', 'IN', '陈明'), ('XYZ', 'MY', 'Mei Lin'), ('ERP', 'CN', '王伟')})
        hit = pricers.answer(rows, 'Who is the XYZ pricer for Malaysia?', 'en')
        self.assertIn('Mei Lin', hit)
        self.assertIn('OPS-101 L1', hit)
        self.assertIn('2026-05-10', hit)
        self.assertNotIn('陈明', hit)
        hit = pricers.answer(rows, '印度 ERP 定价负责人是谁？', 'zh')
        self.assertIn('陈明', hit)
        self.assertNotIn('王伟', hit)

    def test_region_and_system_intersection_no_broad_fallback(self):
        rows = pricers.directory(cards('India ERP pricer: Arun Rao\nIndia CRM pricer: Sara Lee\n'
                                       'MY ERP pricer: Mei Lin'))
        for q in ['List of pricers', 'can u show me all the pricers?', '列出所有定价人']:
            answer = pricers.answer(rows, q, 'en')
            for name in ('Arun Rao', 'Sara Lee', 'Mei Lin'):
                self.assertIn(name, answer)
        self.assertIn('Sara Lee', pricers.answer(rows, 'who handles pricing in India?', 'en'))
        answer = pricers.answer(rows, 'Who is the India ERP pricer?', 'en')
        self.assertIn('Arun Rao', answer)
        self.assertNotIn('Sara Lee', answer)
        self.assertNotIn('Mei Lin', answer)
        for q in ['SG ERP pricer', 'pricer for missingSystem', 'pricers Brazil', 'MY CRM pricer',
                  '定价人名单 西班牙', 'Who handles pricing in Iceland?']:
            self.assertIn('No matching', pricers.answer(rows, q, 'en'))
        self.assertIn('未找到', pricers.answer([], '定价人名单', 'zh'))
        for q in ('Which case is a duplicate?', '谁处理了工单？', 'Who handles these?', 'Pricing is wrong.'):
            self.assertIsNone(pricers.answer(rows, q, 'en'))

    def test_cite_the_supporting_line_even_after_referral(self):
        original = cards('MY ERP pricer: Mei Lin')
        referred = cards('Please contact Mei Lin for MY ERP pricing.', 'OPS-103', '2026-05-12')
        rows = pricers.directory(original+referred)
        self.assertEqual(rows[0]['last_date'], '2026-05-12')
        answer = pricers.answer(rows, '定价人名录', 'zh-CN')
        self.assertIn('OPS-101 L1', answer)
        self.assertNotIn('OPS-103', answer)

    def test_comment_dates_and_deduplication(self):
        raw = dict(id='jira:OPS-101', source='OPS-101', title='Quote', tickets=['OPS-101'],
                   status='resolved', when='2026-05-01T00:00:00Z', updated='2026-05-29T00:00:00Z',
                   text='Reported in a Jira comment\nMY ERP pricer: Mei Lin\n印度 ERP 定价人：陈明',
                   comment_ranges=[dict(line=2, last=3, date='2026-05-15T12:00:00Z')],
                   jira_labels=[], comment_coverage='selected')
        cards = relay_core.summarize(raw)['evidence']
        rows = pricers.directory(cards)
        self.assertEqual(rows, pricers.directory(reversed(cards)))
        self.assertEqual({r['name'] for r in rows}, {'Mei Lin', '陈明'})
        for r in rows:
            self.assertEqual(r['last_date'], '2026-05-15')
            self.assertEqual(len(r['sources']), 1)

    def test_singular_prompt_uses_ticket_but_directory_remains_global(self):
        rows = pricers.directory(cards('India ERP pricer: Arun Rao\nMY ERP pricer: Mei Lin'))
        scoped = dict(title='MY ERP quote', evidence=[dict(field='Scope', text='Scope: MY ERP')])
        for prompt in ('Who is the pricer?', 'Who is the pricer for this ticket?', '定价人是谁？'):
            with self.subTest(prompt=prompt):
                answer = pricers.answer(rows, prompt, 'en', scoped)
                self.assertIn('Mei Lin', answer)
                self.assertNotIn('Arun Rao', answer)
        for prompt in ('can u show me the list of pricer', 'List of pricers', '定价人名录'):
            self.assertIn('Arun Rao', pricers.answer(rows, prompt, 'en', scoped))
        self.assertIn('Arun Rao', pricers.answer(rows, 'Who is the pricer in India?', 'en', scoped))
        for title in ('ERP quote', 'MY SG ERP quote', 'MY ERP CRM quote', 'Unknown'):
            result = pricers.answer(rows, 'Who is the pricer?', 'en', dict(title=title))
            self.assertIn('Which system and market?', result)
            self.assertNotIn('Mei Lin', result)
            self.assertNotIn('Arun Rao', result)
