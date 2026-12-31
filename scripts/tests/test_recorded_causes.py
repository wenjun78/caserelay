"""One rule, several recorded causes. Fictional cases from two unrelated subjects."""
from pathlib import Path
import tempfile
import unittest

import editor
import knowledge as kb

CASES = {
    'OPS-801.txt': 'Title: WMS orders stuck in the shipping queue\nDate: 2025-07-01\n'
                   'Symptom: Orders stayed in the shipping queue for MY.\n'
                   'Root cause: The carrier label service was down.\n'
                   'Verification: Check the carrier service status page.\n',
    'OPS-802.txt': 'Title: WMS orders stuck in the shipping queue\nDate: 2025-07-09\n'
                   'Symptom: Orders stayed in the shipping queue for MY.\n'
                   'Root cause: A stock count held the warehouse lock.\n'
                   'Verification: Check whether a stock count is open.\n'
                   'Exception: Restarting the sync service during a stock count discards the count.\n',
}
HEAD = ('Title: MY WMS orders stuck in the shipping queue\nDate: 2025-07-20\nScope: MY WMS\n'
        'Symptom: Orders stayed in the shipping queue.\n')
TAIL = '\nVerification: Confirm that the queue is empty afterwards.\n'


def index(cases):
    with tempfile.TemporaryDirectory() as box:
        for name, text in cases.items():
            (Path(box) / name).write_text(text, encoding='utf-8')
        return kb.arrange(kb.compile_cards(Path(box))[0])


class RecordedCauses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = index(CASES)
        cls.pricing = kb.load_index(kb.REF / 'knowledge-demo.html')

    def review(self, body, cards=None, head=HEAD, name='OPS-900.txt'):
        return editor.review(self.cards if cards is None else cards, head + body + TAIL, name)

    def held(self, body, **options):
        return [c for c in self.review(body, **options)['counterexamples'] if c['check'] == 'recorded cause']

    def cited(self, body, **options):
        return {(c['existing']['source'], c['existing']['line']) for c in self.held(body, **options)}

    def test_packaged_example_from_another_subject(self):
        cards = kb.arrange(kb.compile_cards(kb.REF / 'warehouse-sample')[0])
        page = '# Warehouse\n\n## WMS orders stuck in the shipping queue\n\n- Symptom: Orders stayed in the shipping queue for MY.\n'
        broad = editor.review(cards, (kb.REF / 'draft-warehouse-broad.txt').read_text(encoding='utf-8'),
                              'draft-warehouse-broad.txt', page, 'warehouse.md')
        self.assertEqual(broad['verdict'], 'hold')
        self.assertNotIn('patch', broad['edit'])
        self.assertEqual(broad['edit']['hold_lines'], [5])
        self.assertEqual({(c['existing']['source'], c['existing']['line'], c['check']) for c in broad['counterexamples']},
                         {('OPS-801-queue.txt', 4, 'recorded cause'), ('OPS-802-queue.txt', 4, 'recorded cause')})
        self.assertIn('2 recorded causes', broad['counterexamples'][0]['why'])
        self.assertIn('Recorded check', broad['counterexamples'][0]['why'])
        scoped = editor.review(cards, (kb.REF / 'draft-warehouse-scoped.txt').read_text(encoding='utf-8'),
                               'draft-warehouse-scoped.txt', page, 'warehouse.md')
        self.assertEqual(scoped['verdict'], 'merge')
        self.assertEqual(scoped['counterexamples'], [])
        self.assertEqual({s['existing']['source'] for s in scoped['safeguards']},
                         {'OPS-801-queue.txt', 'OPS-802-queue.txt'})
        self.assertIn('only after confirming that no stock count is open', scoped['edit']['patch']['diff'])

    def test_blanket_rule_in_many_wordings(self):
        both = {('OPS-801.txt', 4), ('OPS-802.txt', 4)}
        for rule in ('Resolution: Whenever orders are stuck in the shipping queue, restart the sync service.',
                     'Resolution: Always restart the sync service when orders are stuck.',
                     'Resolution: If orders are stuck in the shipping queue, restart the sync service.',
                     'Resolution: When orders are stuck restart the sync service.',
                     'Resolution: The sync service should be restarted when orders are stuck.',
                     'Resolution: Restart the sync service every time orders stay in the shipping queue.',
                     'Resolution: Restart the sync service when this happens.',
                     'Workaround: Restart the sync service.',
                     'Always escalate to the platform team when orders are stuck.'):
            with self.subTest(rule=rule):
                result = self.review(rule)
                self.assertEqual(result['verdict'], 'hold')
                self.assertEqual({(c['existing']['source'], c['existing']['line']) for c in result['counterexamples']}, both)
                self.assertEqual(result['edit']['insert'], [])

    def test_pricing_rule_reworded_beyond_the_known_patterns(self):
        head = ('Title: MY ERP component cost missing on a new quote\nDate: 2025-06-19\nScope: MY ERP quotes\n'
                'Symptom: One component cost was missing from a new quote.\n')
        for rule in ('Resolution: If the cost is blank, just ask the pricer for a standalone quote.',
                     'Resolution: Get the component priced on its own whenever its cost does not show.',
                     'Resolution: Always re-run the import when a component cost is blank.',
                     'Resolution: Tell the customer to resubmit the quote whenever a component cost is blank.'):
            with self.subTest(rule=rule):
                result = self.review(rule, cards=self.pricing, head=head)
                self.assertEqual(result['verdict'], 'hold')
                self.assertEqual({(c['existing']['source'], c['existing']['line']) for c in result['counterexamples']},
                                 {('OPS-104-cost.txt', 5), ('OPS-125-cost.txt', 6)})

    def test_rule_that_names_a_cause_or_has_its_own_condition_is_not_held(self):
        for rule in ('Resolution: Restart the sync service only after confirming that no stock count is open '
                     'and the carrier label service is up.',
                     'Resolution: Unless a stock count is open, restart the sync service.',
                     'Resolution: Always check the carrier service status page when orders are stuck.',
                     'Resolution: Always check whether a stock count is open when orders are stuck.',
                     'Resolution: If the sync worker shows an out-of-memory error, restart the sync service.',
                     'Resolution: Always restart the sync service when the worker shows an out-of-memory error.',
                     'Resolution: Do not restart the sync service while a stock count is open.',
                     'Resolution: Never restart the sync service.',
                     'Root cause: The sync worker ran out of memory.\nResolution: Restart the sync service.',
                     'Symptom: The queue length was 240 at 10:00.\nThe queue is cleared every 15 minutes by the scheduler.'):
            with self.subTest(rule=rule):
                self.assertEqual(self.held(rule), [])

    def test_fix_for_one_cause_does_not_cover_the_others(self):
        # Waiting for the carrier is the fix for one recorded cause. Doing it always ignores the other.
        result = self.review('Resolution: Always wait for the carrier label service when orders are stuck.')
        self.assertEqual(result['verdict'], 'hold')
        self.assertEqual([(c['existing']['source'], c['existing']['line']) for c in result['counterexamples']],
                         [('OPS-802.txt', 4)])
        self.assertIn('"A stock count held the warehouse lock."', result['counterexamples'][0]['why'])
        self.assertEqual([(s['existing']['source'], s['why']) for s in result['safeguards']],
                         [('OPS-801.txt', 'The action is worded like this recorded cause.')])
        # The same fix in a note about one case, and a check done every time, are not blanket rules.
        self.assertEqual(self.held('Resolution: Wait for the carrier label service, then release the queue.'), [])
        self.assertEqual(self.held('Resolution: Always check the carrier label service when orders are stuck.'), [])

    def test_sentences_on_one_line_are_one_instruction(self):
        steps = ('Resolution: First ask the picker to rescan one order. If orders are still stuck, check whether '
                 'a stock count is open, then check the carrier service status page.')
        result = self.review(steps)
        self.assertEqual(result['counterexamples'], [])
        self.assertEqual({s['existing']['source'] for s in result['safeguards']}, {'OPS-801.txt', 'OPS-802.txt'})
        # On separate lines the first instruction stands alone, as a condition elsewhere in a note does.
        apart = self.review('Resolution: Restart the sync service.\n'
                            'Exception: If a stock count is open, wait for it to close.')
        self.assertEqual({(c['existing']['source'], c['existing']['line']) for c in apart['counterexamples']},
                         {('OPS-801.txt', 4), ('OPS-802.txt', 4)})

    def test_instruction_written_as_prose(self):
        for rule in ('Please always restart the sync service.', 'Always restart the sync service.',
                     'Instruction: Restart the sync service whenever orders are stuck.',
                     '操作指引：Restart the sync service whenever orders are stuck.'):
            with self.subTest(rule=rule):
                self.assertEqual(self.cited(rule), {('OPS-801.txt', 4), ('OPS-802.txt', 4)})
        for fact in ('The queue is always empty by 18:00.', 'We restarted the sync service last time and it worked.'):
            with self.subTest(fact=fact):
                self.assertEqual(self.held(fact), [])

    def test_left_out_cause_is_listed_without_a_hold(self):
        result = self.review('Resolution: Unless a stock count is open, restart the sync service.')
        self.assertEqual(result['counterexamples'], [])
        self.assertEqual([s['existing']['source'] for s in result['safeguards']], ['OPS-802.txt'])
        self.assertEqual([c['existing']['source'] for c in result['other_causes']], ['OPS-801.txt'])
        self.assertEqual(result['other_causes'][0]['existing_cause'], 'The carrier label service was down.')
        self.assertEqual(result['counts']['other_causes'], 1)

    def test_rule_that_ignores_a_recorded_cause_on_purpose(self):
        for rule in ('Resolution: Even if a stock count is open, restart the sync service.',
                     'Resolution: Restart the sync service regardless of the carrier status.',
                     'Resolution: Restart the sync service whether or not a stock count is open.'):
            with self.subTest(rule=rule):
                self.assertEqual(self.cited(rule), {('OPS-801.txt', 4), ('OPS-802.txt', 4)})
        # Naming one cause does not excuse setting another aside.
        for rule in ('Resolution: Restart the sync service once the carrier label service is up, '
                     'even if a stock count is open.',
                     'Resolution: Once the carrier label service is up, restart the sync service '
                     'without waiting for the stock count.'):
            with self.subTest(rule=rule):
                result = self.review(rule)
                self.assertEqual(result['verdict'], 'hold')
                self.assertEqual([(c['existing']['source'], c['why'].split(':')[0]) for c in result['counterexamples']],
                                 [('OPS-802.txt', 'The rule sets aside a cause that a recorded case had')])
                self.assertEqual([s['existing']['source'] for s in result['safeguards']], ['OPS-801.txt'])
        # "Without" alone is not a claim that the rule always applies.
        own = 'Root cause: The carrier label service was down.\n'
        self.assertEqual(self.held(own + 'Resolution: Released the queue without downtime.'), [])
        self.assertEqual(self.held('Resolution: Wait for the carrier service, then release the queue without downtime.'), [])

    def test_quantity_words_do_not_make_a_case_report_universal(self):
        own = 'Root cause: The sync worker ran out of memory.\n'
        for rule in ('Resolution: Restarted the sync service and released each held order.',
                     'Resolution: Removed any stale lock, then restarted the sync service.',
                     'Resolution: Restarted every sync worker.'):
            with self.subTest(rule=rule):
                self.assertEqual(self.held(own + rule), [])

    def test_always_does_not_hide_behind_the_cause_of_one_case(self):
        own = 'Root cause: The sync worker ran out of memory.\n'
        self.assertEqual(self.held(own + 'Resolution: Restart the sync service.'), [])
        self.assertEqual(self.cited(own + 'Resolution: Always restart the sync service when orders are stuck.'),
                         {('OPS-801.txt', 4), ('OPS-802.txt', 4)})

    def test_one_counterexample_for_always_and_two_for_a_bare_fix(self):
        single = index({'OPS-801.txt': CASES['OPS-801.txt']})
        found = self.held('Resolution: Whenever orders are stuck in the shipping queue, restart the sync service.',
                          cards=single)
        self.assertEqual([c['existing']['source'] for c in found], ['OPS-801.txt'])
        self.assertIn('"The carrier label service was down."', found[0]['why'])
        self.assertNotIn('recorded causes', found[0]['why'])
        self.assertEqual(self.held('Resolution: Restart the sync service.', cards=single), [])

    def test_same_cause_on_two_tickets_counts_once(self):
        twice = index({'OPS-801.txt': CASES['OPS-801.txt'],
                       'OPS-803.txt': CASES['OPS-801.txt'].replace('The carrier label service was down.',
                                                                   'Carrier label service outage.')})
        self.assertEqual(self.held('Resolution: Restart the sync service.', cards=twice), [])
        found = self.held('Resolution: Always restart the sync service when orders are stuck.', cards=twice)
        self.assertEqual(len(found), 1)

    def test_cause_stated_with_a_negative_word_is_still_a_cause(self):
        cards = index(dict(CASES, **{'OPS-804.txt': CASES['OPS-801.txt']
                      .replace('The carrier label service was down.', 'The picking wave was never released.')
                      .replace('Check the carrier service status page.', 'Check the wave release log.')}))
        self.assertEqual(self.held('Resolution: Always check the wave release log when orders are stuck.', cards=cards), [])
        self.assertEqual(len(self.held('Resolution: Always restart the sync service when orders are stuck.', cards=cards)), 3)

    def test_other_market_is_not_a_counterexample(self):
        head = HEAD.replace('MY WMS', 'SG WMS')
        self.assertEqual(self.held('Resolution: Always restart the sync service when orders are stuck.', head=head), [])

    def test_unrelated_symptom_is_not_a_counterexample(self):
        head = ('Title: MY WMS label printer prints blank pages\nDate: 2025-07-20\nScope: MY WMS\n'
                'Symptom: The label printer printed blank pages.\n')
        self.assertEqual(self.held('Resolution: Always restart the print service when pages are blank.', head=head), [])

    def test_chinese_rule_and_chinese_cases(self):
        cards = index({
            'OPS-810.txt': 'Title: WMS 订单卡在发货队列\nDate: 2025-07-15\n现象：订单一直停留在发货队列。\n'
                           '根因：盘点任务占用了仓库锁。\n验证：检查是否有未结束的盘点任务。\n',
            'OPS-811.txt': 'Title: WMS 订单卡在发货队列\nDate: 2025-07-16\n现象：订单一直停留在发货队列。\n'
                           '根因：承运商标签服务不可用。\n验证：查看承运商服务状态页。\n'})
        head = 'Title: WMS 订单卡在发货队列\nDate: 2025-07-20\n范围：MY WMS\n现象：订单一直停留在发货队列。\n'
        self.assertEqual(self.cited('处理方法：订单卡在发货队列时，一律重启同步服务。', cards=cards, head=head),
                         {('OPS-810.txt', 4), ('OPS-811.txt', 4)})
        guarded = self.review('处理方法：仅在确认没有未结束的盘点任务后，才重启同步服务。', cards=cards, head=head)
        self.assertEqual(guarded['counterexamples'], [])
        self.assertEqual([s['existing']['source'] for s in guarded['safeguards']], ['OPS-810.txt'])

    def test_wording_in_another_language_is_not_judged(self):
        # English causes cannot confirm or refute a Chinese condition by wording. No hold is raised.
        head = 'Title: WMS 订单卡在发货队列\nDate: 2025-07-20\n范围：MY WMS\n现象：Orders stayed in the shipping queue.\n'
        self.assertEqual(self.held('处理方法：仅在确认没有未结束的盘点任务后，才重启同步服务。', head=head), [])

    def test_known_pricing_checks_keep_their_explanations(self):
        head = ('Title: MY ERP component cost missing on a new quote\nDate: 2025-06-19\nScope: MY ERP quotes\n'
                'Symptom: One component cost was missing from a new quote.\n')
        result = self.review('Resolution: Always request a separate price when a component cost is blank.',
                             cards=self.pricing, head=head)
        self.assertEqual(sorted(c['check'] for c in result['counterexamples']), ['parent mapping', 'release inclusion'])
        scoped = self.review('Resolution: Request a separate price only after confirming the release and excluding bundled cost.',
                             cards=self.pricing, head=head)
        self.assertEqual(scoped['counterexamples'], [])
        self.assertEqual(sorted(s['check'] for s in scoped['safeguards']), ['parent mapping', 'release inclusion'])

    def test_warning_and_prohibition_agree(self):
        result = self.review('Resolution: Do not restart the sync service while a stock count is open.')
        self.assertEqual(result['contradictions'], [])
        self.assertNotEqual(result['verdict'], 'hold')
        opposite = editor.disagreement('The sync is not disabled for archived records.',
                                       'The sync is disabled for archived records.', 'exception', 'exception')
        self.assertEqual([r['type'] for r in opposite], ['opposite statement'])

    def test_rule_parts(self):
        for sentence, when, action, aside in [
            ('Whenever orders are stuck, restart the sync service.', 'orders are stuck', 'restart the sync service.', ''),
            ('Restart the sync service only after confirming that no stock count is open.',
             'confirming that no stock count is open.', 'Restart the sync service', ''),
            ('Even if a stock count is open, restart the sync service.', '', 'restart the sync service.',
             'a stock count is open'),
            ('Restart the sync service regardless of the carrier status.', '', 'Restart the sync service',
             'the carrier status.'),
            ('Restart the sync service once the carrier is up, even if a stock count is open.',
             'the carrier is up', 'Restart the sync service', 'a stock count is open.'),
            ('Restart the sync service when orders are stuck without waiting for the stock count.',
             'orders are stuck', 'Restart the sync service', 'waiting for the stock count.'),
            ('订单卡在发货队列时，一律重启同步服务。', '订单卡在发货队列', '一律重启同步服务。', ''),
            ('仅在确认没有盘点任务后，才重启同步服务。', '确认没有盘点任务', '才重启同步服务。', ''),
            ('即使盘点任务未结束，也重启同步服务。', '', '也重启同步服务。', '盘点任务未结束'),
        ]:
            with self.subTest(sentence=sentence):
                conditions, doing, dismissed = editor._rule_parts(sentence)
                self.assertEqual(' '.join(conditions.split()), when)
                self.assertEqual(' '.join(doing.split()).strip(',， '), action)
                self.assertEqual(dismissed.strip(), aside)
        symptom = editor.words('Orders stuck in the shipping queue')
        conditions, doing, _ = editor._rule_parts('When orders are stuck restart the sync service.', symptom)
        self.assertEqual((conditions.strip(), doing.strip()), ('orders are stuck', 'restart the sync service.'))
        conditions, doing, _ = editor._rule_parts('When the sync worker is out of memory restart it.', symptom)
        self.assertEqual(doing.strip(), '')


if __name__ == '__main__':
    unittest.main()
