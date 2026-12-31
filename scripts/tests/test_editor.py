"""Editor review on fictional notes. The cue set below is labelled by hand."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import editor
import knowledge as kb
from relay_core import compile_view, summarize

VALUE, TERM, NEGATION = 'different value', 'opposite term', 'opposite statement'
# (proposed, existing, proposed field, existing field, expected cues)
PAIRS = [
    ('The morning release cutoff is 11:00 for MY.', 'The morning release cutoff is 09:00 for MY.', 'scope', 'scope', {VALUE}),
    ('The sync job runs every 15 minutes.', 'The sync job runs every 30 minutes.', '', '', {VALUE}),
    ('Minimum margin for the channel is 20%.', 'Minimum margin for the channel is 15%.', 'exception', 'exception', {VALUE}),
    ('Approval is required above USD 10,000.', 'Approval is required above USD 5,000.', 'exception', 'exception', {VALUE}),
    ('Retention for the release log is 90 days.', 'Retention for the release log is 30 days.', '', '', {VALUE}),
    ('发布截止时间为每天 11:00。', '发布截止时间为每天 09:00。', '', '', {VALUE}),
    ('Cost data is read from workshop.component_cost for released components.',
     'Cost data is read from workshop.component_price for released components.', 'verification', 'verification', {VALUE}),
    ('The component arrived before the morning release cutoff.',
     'The component arrived after the morning release cutoff.', 'root cause', 'root cause', {TERM}),
    ('Check the release log before refreshing the quote.',
     'Check the release log after refreshing the quote.', 'verification', 'verification', {TERM}),
    ('Price sync is enabled for bundled components.', 'Price sync is disabled for bundled components.', '', '', {TERM}),
    ('Refreshing the quote does not retrieve the released cost.',
     'Refreshing the quote retrieves the released cost.', 'workaround', 'workaround', {NEGATION}),
    ('The import job cannot be rerun after the release.', 'The import job can be rerun after the release.', '', '', {NEGATION}),
    ('刷新报价后无法取得已发布的成本。', '刷新报价后可以取得已发布的成本。', '', '', {NEGATION}),
    # Two incidents seen at different times do not contradict each other.
    ('An imported component was absent from the quote at 14:00.',
     'An imported component was absent from the quote at 09:00.', 'symptom', 'symptom', set()),
    ('The quote showed no cost at 10:15 on Monday.', 'The quote showed no cost at 16:40 on Friday.', '', '', set()),
    ('Mei Lin confirmed the fix on 2025-06-05.', 'Mei Lin confirmed the fix on 2025-06-12.', '', '', set()),
    # The same statement, reworded.
    ('The component arrived after the morning release cutoff.',
     'The component arrived after the morning release cut-off.', 'root cause', 'root cause', set()),
    ('Cost was not found for the imported component.', 'Cost was missing for the imported component.', 'symptom', 'symptom', set()),
    ('报价界面未显示价格。', '报价界面没有价格。', '现象', '现象', set()),
    # Different topics, or a second cause that does not negate the first.
    ('The price was outside the quote validity window.',
     'The component arrived after the morning release cutoff.', 'finding', 'root cause', set()),
    ('Compare effective dates before requesting a new price.',
     'Compare the component import time with the last successful release for MY.', 'verification', 'verification', set()),
    ('The user did not have access to the pricing workspace.',
     'The component was bundled with its parent in the BOM mapping.', 'root cause', 'root cause', set()),
    ('Compare the bundled cost with the standalone price.',
     'Compare the component import time with the last successful release for MY.', 'verification', 'verification', set()),
    ('The component was bundled with its parent in the BOM mapping.',
     'The component was bundled with another part in the BOM mapping.', 'root cause', 'root cause', set()),
]


class Cues(unittest.TestCase):
    def test_labelled_pairs(self):
        for new, old, mine, theirs, expected in PAIRS:
            with self.subTest(new=new):
                found = {r['type'] for r in editor.disagreement(new, old, mine, theirs)}
                self.assertEqual(found, expected)

    def test_wording(self):
        self.assertEqual(editor.stem('released'), editor.stem('releases'))
        self.assertEqual(editor.stem('arrived'), editor.stem('arrive'))
        self.assertEqual(editor.stem('process'), editor.stem('processes'))
        self.assertEqual(editor.words('Costs were refreshed'), editor.words('the cost is refreshing'))
        self.assertEqual(editor.values('at 9:05, 15 mins, 1 day')['time'], {'09:05'})
        self.assertEqual(editor.values('at 9:05, 15 mins, 1 day')['duration'], {'15 minutes', '1 day'})
        self.assertNotIn('object', editor.values('See OPS-104-cost.txt and report.html'))
        self.assertFalse(editor.negated('The cost was not found.'))
        self.assertTrue(editor.negated('The job does not run on Sunday.'))


class Review(unittest.TestCase):
    def setUp(self):
        self.cards = kb.compile_cards(kb.REF / 'knowledge-sample')[0]
        self.page = (kb.REF / 'wiki-example.md').read_text(encoding='utf-8')
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.dir = Path(box.name)

    def check(self, text, name='', page=None):
        return editor.review(self.cards, text, name, page, 'wiki.md')

    def test_flawed_draft(self):
        r = self.check((kb.REF / 'proposal-example.txt').read_text(encoding='utf-8'), 'proposal-example.txt', self.page)
        self.assertEqual(r['verdict'], 'hold')
        self.assertEqual({(d['line'], d['match']) for d in r['duplicates']}, {(4, 'near wording'), (5, 'same wording')})
        self.assertEqual({(c['line'], c['type']) for c in r['contradictions']},
                         {(6, 'opposite term'), (3, 'different owner')})
        self.assertEqual(r['contradictions'][0]['existing']['source'], 'OPS-104-cost.txt')
        self.assertEqual(r['contradictions'][0]['existing']['line'], 5)
        self.assertEqual([m['what'] for m in r['missing']], ['verification', 'distinguishing check', 'source'])
        self.assertEqual(r['edit']['insert'], [])
        self.assertNotIn('patch', r['edit'])
        self.assertEqual(r['new'][0]['claim'], 'Refresh the quote after the next release.')
        self.assertEqual((r['edit']['drop_lines'], r['edit']['hold_lines']), ([4, 5], [3, 6]))
        self.assertEqual(r['counts'], dict(duplicates=2, contradictions=2, other_causes=1, missing=3, new=1,
                                           on_record_conflicts=0))

    def test_corrected_note(self):
        note = kb.REF / 'knowledge-update' / 'OPS-125-cost.txt'
        r = self.check(note.read_text(encoding='utf-8'), note.name, self.page)
        self.assertEqual((r['verdict'], r['contradictions'], r['missing']), ('merge', [], []))
        self.assertEqual([w['existing']['title'] for w in r['withdrawals']], ['Mei Lin · cost'])
        self.assertEqual(len(r['other_causes']), 1)
        self.assertEqual(r['placement']['section'], 'ERP / Investigations / ERP component cost missing after import')
        self.assertTrue(all(line.endswith('[OPS-125, 2025-06-12]') for line in r['edit']['insert']))
        diff = r['edit']['patch']['diff'].splitlines()
        self.assertEqual(r['edit']['patch']['after_lines'], [9, 13])
        # Owner lines land under Contacts. The case lines join the incident list.
        contacts = diff.index(' ## Contacts')
        self.assertLess(next(i for i, line in enumerate(diff) if 'bundled with its parent' in line), contacts)
        self.assertGreater(next(i for i, line in enumerate(diff) if 'Katy Lee' in line), contacts)

    def test_patch_retires_only_the_exact_previous_owner(self):
        note = kb.REF / 'knowledge-update' / 'OPS-125-cost.txt'
        diff = self.check(note.read_text(encoding='utf-8'), note.name, self.page)['edit']['patch']['diff'].splitlines()
        body = [line for line in diff if not line.startswith(('---', '+++', '@@'))]
        self.assertEqual([line for line in body if line.startswith('-')], ['-- MY ERP cost owner: Mei Lin'])
        self.assertEqual(len([line for line in body if line.startswith('+')]), 5)
        self.assertTrue(all(line.startswith(('+- ', '-- ', ' ')) for line in body))
        self.assertEqual(self.page, (kb.REF / 'wiki-example.md').read_text(encoding='utf-8'))

    def test_duplicate_note(self):
        r = self.check('Root cause: The component arrived after the morning release cutoff.\nMY ERP cost owner: Mei Lin\n',
                       page=self.page)
        self.assertEqual((r['verdict'], r['edit']['action'], r['edit']['insert']), ('duplicate', 'no edit needed', []))
        self.assertEqual({d['match'] for d in r['duplicates']}, {'same wording', 'same assignment'})
        self.assertNotIn('patch', r['edit'])

    def test_new_topic(self):
        text = ('Title: WMS label printer offline\nDate: 2025-06-20\n'
                'Symptom: Shipping labels stopped printing in the SG warehouse.\n'
                'Root cause: The print spooler queue was full.\nVerification: Confirm the queue length is zero.\n')
        r = self.check(text, 'OPS-190-printer.txt', self.page)
        self.assertEqual((r['verdict'], r['placement']['new_section'], r['placement']['anchor']), ('add', True, None))
        self.assertEqual(r['placement']['section'], 'WMS / Investigations / WMS label printer offline')
        self.assertEqual((r['duplicates'], r['contradictions'], r['related'], r['missing']), ([], [], [], []))
        patch = r['edit']['patch']
        self.assertEqual((patch['new_heading'], patch['basis']), (True, 'end of page'))
        self.assertIn('+## WMS label printer offline', patch['diff'])

    def test_missing_conditions(self):
        r = self.check('The component cost is missing after import. Refresh the quote.')
        self.assertEqual(r['verdict'], 'revise')
        self.assertEqual(r['edit']['insert'], [])
        self.assertEqual({m['what'] for m in r['missing']},
                         {'verification', 'scope', 'system', 'source', 'date', 'precondition'})
        complete = ('Title: ERP component cost missing after import\nDate: 2025-06-18\n'
                    'Workaround: Refresh the quote once the next release has finished for MY.\n'
                    'Verification: Confirm the component appears in the release log.\n')
        self.assertEqual(self.check(complete, 'OPS-188.txt')['missing'], [])

    def test_same_ticket_cause(self):
        text = ('Title: ERP component cost missing after import\nDate: 2025-06-09\n'
                'Symptom: An imported component was absent from the quote.\n'
                'Root cause: The exchange rate table was not loaded for MY.\n'
                'Verification: Compare the rate table load time with the import.\n')
        r = self.check(text, 'OPS-104-revision.txt')
        self.assertEqual([(c['line'], c['type']) for c in r['contradictions']], [(4, 'different cause on the same ticket')])
        self.assertEqual((r['verdict'], r['other_causes']), ('hold', []))
        other = self.check(text, 'OPS-131.txt')
        self.assertEqual((other['verdict'], len(other['other_causes']), other['contradictions']), ('merge', 1, []))

    def test_owner_text_changed_needs_review(self):
        note = kb.REF / 'knowledge-update' / 'OPS-125-cost.txt'
        different = self.page.replace('MY ERP cost owner: Mei Lin', 'Mei Lin handles ERP cost for MY and SG.')
        result = self.check(note.read_text(encoding='utf-8'), note.name, different)
        self.assertEqual(result['verdict'], 'revise')
        self.assertIn('owner wording', [g['what'] for g in result['missing']])
        self.assertNotIn('patch', result['edit'])

    def test_proposals_need_both_a_condition_and_a_check(self):
        topic = ('Title: MY ERP component cost missing\nDate: 2025-06-18\n'
                 'Resolution: Refresh the quote')
        for suffix, missing in [
            ('.\nVerification: Confirm the current import is in the release log.', 'precondition'),
            (' only after the next release.', 'verification'),
            (' only after the next release.\nVerification: Check pending.', 'verification'),
        ]:
            result = self.check(topic + suffix, 'OPS-178.txt', self.page)
            self.assertEqual(result['verdict'], 'revise')
            self.assertIn(missing, [g['what'] for g in result['missing']])
            self.assertNotIn('patch', result['edit'])
        minimal = self.check('Title: ERP MY component cost\nDate: 2025-02-30\nResolution: Refresh.',
                             'OPS-180.txt', self.page)
        self.assertEqual(minimal['verdict'], 'revise')
        self.assertTrue({'date', 'verification', 'precondition'} <= {g['what'] for g in minimal['missing']})

    def test_no_patch_for_truncated_condition(self):
        text = ('Title: MY ERP cost report\nDate: 2025-06-18\n'
                'Symptom: One component cost was blank.\n'
                'Resolution: If ' + 'many things ' * 34 + 'are false do not refresh.')
        result = self.check(text, 'OPS-178.txt', self.page)
        self.assertEqual(result['verdict'], 'revise')
        self.assertGreater(result['withheld_lines'], 0)
        self.assertNotIn('patch', result['edit'])

    def test_different_market_is_no_contradiction(self):
        old = 'The MY ERP release cutoff is 09:00.'
        cards = kb.from_source('OPS-101.txt', 'file', 'Root cause: ' + old)
        for market, verdict in [('MY', 'hold'), ('Malaysia', 'hold'), ('SG', 'add'),
                                ('Singapore', 'add'), ('新加坡', 'add')]:
            with self.subTest(market=market):
                statement = f'The {market} ERP release cutoff is 11:00.'
                draft = ('Title: ERP release\nDate: 2025-06-19\nRoot cause: ' + statement +
                         '\nVerification: Compare the release log with the recorded cutoff.')
                result = editor.review(cards, draft, name='OPS-202.txt')
                self.assertEqual(result['verdict'], verdict)
                if verdict == 'add':
                    self.assertEqual(editor.disagreement(statement, old), [])
                    self.assertEqual(result['contradictions'], [])
                    difference = result['scope_differences'][0]
                    self.assertEqual(difference['dimensions']['market'], {'proposed': ['SG'], 'existing': ['MY']})
                    self.assertEqual(difference['existing']['source'], 'OPS-101.txt')

    def test_scope_applies_to_the_whole_note_and_individual_claims(self):
        for prior, new, dimension in [('MY', 'SG', 'market'), ('ERP', 'PIM', 'system'),
                                      ('UAT', 'production', 'environment'), ('FR20', 'FR21', 'organization')]:
            with self.subTest(dimension=dimension):
                cards = kb.from_source('OPS-501.txt', 'file', 'Scope: ' + prior +
                                       '\nRoot cause: The morning release cutoff is 09:00.')
                text = ('Title: Release cutoff\nDate: 2025-06-18\nScope: ' + new +
                        '\nRoot cause: The morning release cutoff is 11:00.\n'
                        'Verification: Verify the morning release schedule.')
                result = editor.review(cards, text, 'OPS-502.txt')
                self.assertEqual(result['contradictions'], [])
                self.assertTrue(any(dimension in d['dimensions'] for d in result['scope_differences']))
                self.assertIn(result['verdict'], ('add', 'merge'))

    def test_referenced_ticket_is_not_the_draft_identity(self):
        text = ('Title: MY ERP component cost missing after import\nDate: 2025-06-09\n'
                'Symptom: An imported component was absent from the quote.\n'
                'Root cause: The exchange rate table was not loaded for MY.\n'
                'Verification: Compare the exchange rate and import times with OPS-104.\n')
        result = self.check(text, 'OPS-204.txt')
        self.assertEqual(result['verdict'], 'merge')
        self.assertEqual(result['contradictions'], [])

    def price_rule(self, sentence, cards=None):
        if cards is None:
            cards = kb.load_index(kb.REF / 'knowledge-demo.html')
        note = ('Title: MY ERP component cost missing on a new quote\nDate: 2025-06-19\n'
                'Scope: MY ERP quotes\nSymptom: One component cost was missing from a new quote.\n'
                f'Resolution: {sentence}\n'
                'Verification: Confirm release inclusion (OPS-104) and check the parent cost mapping (OPS-125).')
        return editor.review(cards, note, 'draft.txt', self.page)

    def test_one_change_rule_is_held_then_proposed(self):
        for bad, good in [
            ('Always request a separate price when a component cost is blank.',
             'Request a separate price only after confirming the release and excluding bundled cost.'),
            ('只要组件成本缺失，就必须单独补价。',
             '仅在确认发布批次已包含该组件，并核实成本未计入上级部件后，才申请单独补价。'),
        ]:
            with self.subTest(bad=bad):
                result = self.price_rule(bad)
                self.assertEqual(result['verdict'], 'hold')
                self.assertNotIn('patch', result['edit'])
                self.assertEqual(result['edit']['hold_lines'], [5])
                self.assertEqual({(d['existing']['source'], d['existing']['line']) for d in result['counterexamples']},
                                 {('OPS-104-cost.txt', 5), ('OPS-125-cost.txt', 6)})
                valid = self.price_rule(good)
                self.assertEqual(valid['verdict'], 'merge')
                self.assertEqual(valid['counterexamples'], [])
                self.assertEqual({s['check'] for s in valid['safeguards']}, {'parent mapping', 'release inclusion'})
                patch = valid['edit']['patch']
                self.assertEqual(patch['after_lines'], [9])
                self.assertIn(good, patch['diff'])
                self.assertNotIn(bad, patch['diff'])

    def test_pricing_condition_must_address_actual_evidence(self):
        for rule in ('Request a separate price only after confirming the release.',
                     'A separate price is required even if the cost is already bundled with the parent.',
                     'Charge the customer separately for every component.',
                     'Request a separate price only after confirming the release or excluding bundled cost.',
                     'Request a separate price only after confirming a failed release and excluding bundled cost.',
                     'Request a separate price after confirming the release without excluding bundled cost.',
                     'Request a separate price after confirming the release and not excluding bundled cost.'):
            with self.subTest(rule=rule):
                result = self.price_rule(rule)
                self.assertEqual(result['verdict'], 'hold')
                self.assertIn('parent mapping', [d['check'] for d in result['counterexamples']])
        only_release = self.price_rule('Always request a separate price when cost is missing.', self.cards)
        self.assertEqual([d['check'] for d in only_release['counterexamples']], ['release inclusion'])
        negative = self.price_rule('Do not request a separate price if the parent already includes the component cost.')
        self.assertEqual(negative['counterexamples'], [])

    def test_pricing_scope_must_match_observed_evidence(self):
        cards = kb.from_source('OPS-180.txt', 'file',
                               'Root cause: The component in SG was already bundled with its parent.')
        result = self.price_rule('Always request a separate price when a component cost is blank.', cards)
        self.assertEqual(result['counterexamples'], [])
        self.assertNotEqual(result['verdict'], 'hold')

    def test_handover_and_tables(self):
        r = self.check('Mei Lin is no longer the ERP cost owner for MY.\nTable: workshop.component_cost\n'
                       'Table: workshop.release_audit\n', 'OPS-150.txt')
        self.assertEqual(len(r['withdrawals']), 1)
        self.assertEqual(r['tables'], dict(known=['workshop.component_cost'], new=['workshop.release_audit']))
        self.assertEqual(r['contradictions'], [])

    def test_withheld_and_empty(self):
        r = self.check('Root cause: The mapping file was stale.\npassword = hunter2-secret\n', 'OPS-151.txt')
        self.assertEqual(r['withheld_lines'], 1)
        self.assertNotIn('hunter2', json.dumps(r))
        for text in ['', 'Title: Only a heading\nDate: 2025-06-01\n', 'password = hunter2-secret']:
            with self.assertRaisesRegex(ValueError, 'no reviewable statement'):
                self.check(text)

    def test_recorded_notes_are_recognised(self):
        # A note that is already in the index repeats it and contradicts nothing.
        for source in sorted((kb.REF / 'knowledge-sample').glob('*.txt')):
            with self.subTest(source=source.name):
                r = self.check(source.read_text(encoding='utf-8'), source.name)
                self.assertEqual((r['verdict'], r['contradictions'], r['new']), ('duplicate', [], []))
        # Each bundled note reviewed against the others raises no contradiction.
        for source in sorted((kb.REF / 'knowledge-sample').glob('*.txt')):
            others = [c for c in self.cards if c['source'] != source.name]
            r = editor.review(others, source.read_text(encoding='utf-8'), source.name)
            self.assertEqual(r['contradictions'], [], source.name)

    def test_page_secrets_and_long_notes(self):
        page = self.page.replace('- Verification: compare', '- Runbook link https://wiki.example.test/erp token=abc123\n- Verification: compare')
        note = kb.REF / 'knowledge-update' / 'OPS-125-cost.txt'
        patch = self.check(note.read_text(encoding='utf-8'), note.name, page)['edit']['patch']
        self.assertGreaterEqual(patch['withheld_context'], 1)
        self.assertNotIn('abc123', patch['diff'])
        self.assertNotIn('wiki.example.test', patch['diff'])
        long = '\n'.join(f'Finding: The release batch {n} finished late for market code {n}.' for n in range(editor.MAX_CLAIMS + 1))
        with self.assertRaisesRegex(ValueError, 'Split it by topic'):
            self.check(long)

    def test_index_that_disagrees_with_itself(self):
        box = self.dir / 'two'
        box.mkdir()
        (box / 'OPS-301.txt').write_text('Scope: The morning release cutoff is 09:00 for MY.\n', encoding='utf-8')
        (box / 'OPS-302.txt').write_text('Scope: The morning release cutoff is 11:00 for MY.\n', encoding='utf-8')
        cards = kb.compile_cards(box)[0]
        r = editor.review(cards, 'Scope: The morning release cutoff is 11:00 for MY.\n', 'OPS-303.txt')
        # The note repeats one record, so it is not held. The reviewer still learns that two records disagree.
        self.assertEqual((r['verdict'], r['contradictions']), ('duplicate', []))
        self.assertEqual([(c['type'], c['existing']['source']) for c in r['on_record_conflicts']],
                         [('different value', 'OPS-301.txt')])
        third = editor.review(cards, 'Scope: The morning release cutoff is 14:00 for MY.\n', 'OPS-304.txt')
        self.assertEqual((third['verdict'], {c['existing']['source'] for c in third['contradictions']}),
                         ('hold', {'OPS-301.txt', 'OPS-302.txt'}))

    def test_planted_contradictions(self):
        # Fictional rules, each stated once. A draft that changes one detail must be held with the right cue.
        rules = [
            ('The record arrived after the 09:00 release cutoff.', 'The record arrived after the 12:00 release cutoff.', VALUE),
            ('The cache is refreshed every 30 minutes.', 'The cache is refreshed every 75 minutes.', VALUE),
            ('Approval is required above 15% discount.', 'Approval is required above 22% discount.', VALUE),
            ('The upload cannot be repeated within 30 days.', 'The upload cannot be repeated within 35 days.', VALUE),
            ('The export job runs before the nightly consolidation.', 'The export job runs after the nightly consolidation.', TERM),
            ('The sync is disabled for archived records.', 'The sync is enabled for archived records.', TERM),
            ('The item was bundled with its parent in the mapping table.',
             'The item was not bundled with its parent in the mapping table.', NEGATION),
        ]
        box = self.dir / 'rules'
        box.mkdir()
        for n, (rule, _, _) in enumerate(rules):
            (box / f'OPS-{400 + n}.txt').write_text(
                f'Title: ERP case {n}\nDate: 2025-05-{n + 1:02d}\nRoot cause: {rule}\n', encoding='utf-8')
        cards = kb.compile_cards(box)[0]
        for n, (rule, changed, cue) in enumerate(rules):
            with self.subTest(rule=rule):
                same = editor.review(cards, f'Root cause: {rule}\n', 'OPS-500.txt')
                self.assertEqual((same['verdict'], same['contradictions']), ('duplicate', []))
                held = editor.review(cards, f'Root cause: {changed}\n', 'OPS-501.txt')
                self.assertEqual(held['verdict'], 'hold')
                self.assertEqual([(c['type'], c['existing']['source']) for c in held['contradictions']],
                                 [(cue, f'OPS-{400 + n}.txt')])

    def test_jira_view(self):
        data = json.loads((kb.REF / 'replay.json').read_text(encoding='utf-8'))
        view = compile_view([summarize(r) for r in data if not r.get('stage')], [])
        self.assertTrue(any(c.get('origin') == 'Jira' for c in view))
        r = editor.review(view, 'Root cause: The import missed the release cutoff.\n', 'OPS-160.txt')
        self.assertTrue(r['related'])
        self.assertTrue(all(x.get('part') == 'Jira issue' for x in r['related']))
        held = self.price_rule('Always request a separate price when the cost is missing.', view)
        # Jira replay places OPS-104 in SG, so only the MY example applies.
        self.assertEqual([x['existing']['source'] for x in held['counterexamples']], ['OPS-125'])
        self.assertGreater(held['counterexamples'][0]['existing']['line'], 0)

    def test_cli(self):
        index = self.dir / 'index.html'
        kb.write_index(self.cards, index, False)
        script = Path(editor.__file__)

        def run(*args, stdin=None):
            return subprocess.run([sys.executable, '-X', 'utf8', '-B', script, *map(str, args)], input=stdin,
                                  capture_output=True, text=True, encoding='utf-8')
        done = run(index, kb.REF / 'proposal-example.txt', '--wiki', kb.REF / 'wiki-example.md')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)['verdict'], 'hold')
        piped = run(index, '-', stdin='Root cause: The component arrived after the morning release cutoff.\n')
        self.assertEqual(json.loads(piped.stdout)['verdict'], 'duplicate')
        bad = self.dir / 'note.dat'
        bad.write_text('Root cause: ignored.', encoding='utf-8')
        for args in [(index, bad), (self.dir / 'missing.html', kb.REF / 'proposal-example.txt'),
                     (index, kb.REF / 'proposal-example.txt', '--wiki', index)]:
            self.assertNotEqual(run(*args).returncode, 0)


if __name__ == '__main__':
    unittest.main()
