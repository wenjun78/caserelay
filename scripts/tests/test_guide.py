"""Incident guidance with fictional records and isolated reviewer interactions."""
import copy
import unittest

import guide


class Guide(unittest.TestCase):
    def setUp(self):
        self.case = dict(key='OPS-143', status='open', date='2026-06-13', title='ERP component cost missing',
                         summary='MY quote missing cost after import.', evidence=[],
                         similar=[dict(key='OPS-125', matched=['cost','component'], differences=['release'])],
                         duplicates=[dict(key='OPS-144', reason='Same item and date')],
                         handlers=[dict(name='Sample A', count=3, timed=2, metric='worklog', median_hours=1.5,
                                        keys=['OPS-125'])])
        self.old = dict(key='OPS-125', status='resolved', date='2026-06-02', title='ERP component cost missing',
                        summary='MY quote missing component cost after import.',
                        evidence=[dict(line=6, text='Included in the parent assembly.')])
        self.tickets = [self.case, self.old, dict(self.case, key='OPS-144')]
        self.rule = dict(key='OPS-125', version=2, title='MY ERP component cost',
                         text='Scope: MY ERP\nVerification: Compare the bundled cost.')
        self.draft = dict(key='OPS-143', text='Symptom: Missing amount.\nResolution: Compare both values.',
                          status='pending', issues=[], messages=[])

    def test_only_applicable_approved_notes(self):
        advice = guide.advise(self.case, self.tickets, [self.rule])
        self.assertEqual(advice['guidance'], [self.rule])
        self.assertIn('OPS-125 v2', ' '.join(advice['steps']))
        self.assertIn('bundled', ' '.join(advice['steps']))
        self.assertEqual(guide.advise(self.case, self.tickets, [])['guidance'], [])
        for rule in (dict(self.rule, stale=True), dict(self.rule, status='pending'), dict(self.rule,status='approved'),
                     dict(self.rule, key='OPS-144'), dict(self.rule, key='OPS-555'),
                     dict(self.rule, text='Scope: SG ERP'), dict(self.rule, text='Scope: MY PIM'),
                     dict(self.rule,text='Scope: MY ERP UAT')):
            with self.subTest(rule=rule):
                self.assertEqual(guide.advise(self.case, self.tickets, [rule])['guidance'], [])

    def test_snapshot_index_reuse(self):
        idx = guide.prepare(self.tickets, [self.rule])
        for lang in ('en','zh'):
            self.assertEqual(guide.advise(self.case,self.tickets,idx,lang),
                             guide.advise(self.case,self.tickets,[self.rule],lang))
        next_snapshot = [self.case]
        next_idx = guide.prepare(next_snapshot, [self.rule])
        self.assertFalse(guide.advise(self.case,next_snapshot,next_idx)['guidance'])

    def test_no_unconfirmed_scope(self):
        self.case['summary'] = 'Quote missing cost.'
        self.assertFalse(guide.advise(self.case, self.tickets, [self.rule])['guidance'])

    def test_project_boundary_even_with_linked_ticket_or_cached_guidance(self):
        for linked in [self.case['similar'], []]:
            other = dict(self.case, key='OTHER-143', similar=linked, guidance=[self.rule])
            tickets = [other, self.old]
            self.assertFalse(guide.advise(other, tickets, [self.rule])['guidance'])
            self.assertNotIn('Compare the bundled cost.', guide.answer(other, tickets, 'Next check?'))

    def test_explicit_scope_requires_exact_identifier_in_target(self):
        for scope, identifier in [('Scope: MY ERP, SKU RED7 only', 'RED7'),
                                  ('范围：MY ERP，仅限型号 AB-901', 'AB-901'),
                                  ('Scope: MY ERP, product 093124', '093124'),
                                  ('Scope: MY ERP, Falcon only', 'Falcon')]:
            restricted = dict(self.rule, text=scope+'\nInstruction: Check the exception form.')
            index = guide.prepare(self.tickets, [restricted])
            for supplied in ['', 'BLUE9', identifier + '0', 'Z-' + identifier]:
                case = dict(self.case, summary='MY quote missing cost. SKU ' + supplied)
                with self.subTest(scope=scope, supplied=supplied):
                    self.assertFalse(guide.advise(case, self.tickets, index)['guidance'])
            case = dict(self.case, summary='MY quote missing cost. SKU ' + identifier.lower())
            self.assertEqual(guide.advise(case, self.tickets, index)['guidance'], [restricted])

    def test_ambiguous_scope_and_specific_check_do_not_become_global(self):
        for detail in ['Scope: MY ERP except SKU RED7', 'Scope: MY ERP\n范围：仅限 RED7',
                       'Scope: MY ERP\nInstruction: Request the RED7 exception form.',
                       'Scope: MY ERP\n操作指引：核实组件 C-018 的成本。']:
            rule = dict(self.rule, text=detail)
            self.assertFalse(guide.advise(self.case, self.tickets, [rule])['guidance'])

    def test_strong_independent_match(self):
        self.case['similar'] = []
        self.assertTrue(guide.advise(self.case, self.tickets, [self.rule])['guidance'])
        self.case.update(title='ERP transfer',summary='MY report failed.')
        self.assertFalse(guide.advise(self.case, self.tickets, [self.rule])['guidance'])

    def test_fallback_and_bilingual_guidance(self):
        self.assertIn('Compare OPS-144', guide.advise(self.case, self.tickets, [])['steps'][0])
        result=guide.answer(self.case,self.tickets,'下一步查什么','zh')
        self.assertIn('发布日志', result)
        self.assertIn('上级部件', result)
        for title, answer_fragment in (('Permission missing','role'),('Feed sync failed','batch'),
                                        ('Wrong price','currency'),('Unknown','timestamp')):
            case=dict(self.case, title=title, summary='')
            self.assertIn(answer_fragment, guide.answer(case,self.tickets,'What should I check?'))

    def test_advice_is_read_only_and_cited(self):
        self.case.update(guide.advise(self.case, self.tickets, [self.rule]))
        before = copy.deepcopy(self.tickets)
        for prompt, expected in [('similar tickets', ['OPS-125', 'release']),('any duplicate?', ['OPS-144','Same item']),
                                 ('source for OPS-125',['L6','parent assembly','OPS-125']),
                                 ('OPS-991',['outside this snapshot']),('approved knowledge',['OPS-125 v2','bundled cost'])]:
            with self.subTest(prompt=prompt):
                answer = guide.answer(self.case, self.tickets, prompt)
                for item in expected:
                    self.assertIn(item, answer)
        self.assertEqual(before, self.tickets)
        self.assertIn('No approved rule',guide.answer(self.case, [self.case], 'wiki'))

    def test_assignment_time_labels(self):
        candidate = self.case['handlers'][0]
        for metric, label in [('worklog','issue worklog'),('elapsed','creation to resolution'),('unknown','unavailable')]:
            candidate['metric'] = metric
            reply = guide.answer(self.case,self.tickets,'Who to assign?')
            self.assertIn('manually',reply)
            self.assertIn(label,reply)
            self.assertIn('3 related cases',reply)
            if metric!='unknown':
                self.assertIn('1.5 h across 2 tickets',reply)
        self.case['handlers'] = []
        self.assertIn('手动分配',guide.answer(self.case,self.tickets,'分配给谁？','zh'))

    def test_discuss_does_not_change_draft(self):
        before=copy.deepcopy(self.draft)
        for prompt,needle in [('what about bundled costs?', 'parent assembly'), ('missing release','release log'),
                               ('scope too broad','market'),('what now?', 'line')]:
            self.assertIn(needle,guide.discuss(self.draft,self.case,prompt))
        self.assertEqual(before,self.draft)

    def test_feedback_asks_for_evidence_without_editing(self):
        draft = dict(self.draft,before="Resolution: Check storage.")
        response = guide.discuss(draft,self.old,"I disagree with the cause.")
        self.assertIn("L6",response)
        self.assertIn("Compare both values.",response)
        self.assertIn("unchanged",response)
        delta = guide.discuss(draft,self.old,"What changed?")
        self.assertIn("− Resolution: Check storage.",delta)
        self.assertIn("+ Resolution: Compare both values.",delta)

    def test_first_check_and_previous_handler(self):
        self.old['handler']="Sample B"
        self.assertIn("Sample B",guide.answer(self.case,self.tickets,"Who handled OPS-125?"))
        self.assertIn("OPS-144",guide.answer(self.case,self.tickets,"What should I check first?"))
        self.assertIn("outside",guide.answer(self.case,self.tickets,"Who was assigned to OPS-999?"))

    def test_revise_one_passage(self):
        before=copy.deepcopy(self.draft)
        for text,expected in [
                ('Add a check for bundled cost','parent assembly'),
                ('Add: Verify the release log.','Verification: Verify the release log.'),
                ('Include a release check','release log'),
                ('Replace: Compare both values. -> Verify the imported line.','Resolution: Verify the imported line.'),
                ('补充：核实发布日期。','验证：核实发布日期。'),
                ('替换：Missing amount. -> 组件成本缺失。','Symptom: 组件成本缺失。'),
                ('添加合并成本检查','上级部件')]:
            result,reply=guide.rewrite(self.draft,self.case,text)
            self.assertIn(expected,result)
            self.assertIn('fresh decision',reply)
        self.assertEqual(self.draft,before)

    def test_reject_unknown_or_ambiguous_edits(self):
        for prompt in ('Replace: X -> Y','Replace: . -> !','Replace: A -> B -> C',
                       'Please approve and apply', '直接批准', 'Do not add a check for bundled cost',
                       'Add: Withhold\nVerification: wrong', 'Add: password', 'unspecified'):
            result,_ = guide.rewrite(self.draft,self.case,prompt)
            self.assertEqual(result,self.draft['text'])
        proposal,_=guide.rewrite(self.draft,self.case,'Add: Verify the release log.')
        twice,_=guide.rewrite(dict(self.draft,text=proposal), self.case, 'Add: Verify the release log.')
        self.assertEqual(twice,proposal)

    def test_senior_instruction_edits_are_explicit_and_repeatable(self):
        for prompt, line in [('Add instruction: Compare invoice dates.', 'Instruction: Compare invoice dates.'),
                             ('操作指引：检查原始记录。', '操作指引：检查原始记录。'),
                             ('添加操作指引：检查原始记录。', '操作指引：检查原始记录。')]:
            revised, _ = guide.rewrite(self.draft, self.case, prompt)
            self.assertEqual(revised, self.draft['text'] + '\n' + line)
            repeated, _ = guide.rewrite(dict(self.draft, text=revised), self.case, prompt)
            self.assertEqual(repeated, revised)

    def test_all_approved_checks_across_similar_tickets(self):
        self.tickets.append(dict(self.old, key='OPS-104'))
        self.case['similar'].append(dict(key='OPS-104', matched=['cost'], differences=[]))
        lines = ['Instruction: Compare invoice dates.', 'Verification: Inspect the import batch.',
                 '操作指引：检查物料成本。', '验证：对照原始记录。',
                 'Instruction: Compare currencies.', 'Verification: Check the approved price.']
        extra = dict(self.rule, key='OPS-104', version=4, text='Scope: MY ERP\n' + '\n'.join(lines))
        self.case.update(guide.advise(self.case, self.tickets, [self.rule, extra]))
        self.assertEqual(self.case['guidance'][0]['key'], 'OPS-125')
        self.case['guidance'].append(dict(extra, status='pending', text='Instruction: Unapproved text.'))
        for prompt, lang in [('What should I check next?', 'en'), ('下一步检查什么？','zh')]:
            response = guide.answer(self.case, self.tickets, prompt, lang)
            self.assertIn('OPS-125 v2', response)
            self.assertIn('Compare the bundled cost.', response)
            self.assertIn('OPS-104 v4', response)
            self.assertNotIn('Unapproved text', response)
            for line in lines:
                self.assertIn(line, response)


if __name__ == '__main__':
    unittest.main()
