"""Daily change log and source lookup on fictional records."""
import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_jira_read import issue
from test_sync import jira, settings
import caserelay
import knowledge as kb
import relay_core as core

AT = '2025-06-05T00:00:00Z'


def note(n, text='Root cause: missed cutoff.', source=None):
    return kb.card('note', f'Case {n} · Root cause', text, source or f'OPS-{200 + n}.txt', 'file', 1,
                   '2025-06-01', 'ERP', '', [f'OPS-{200 + n}'], basis='reported')


class Box(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.dir = Path(box.name)
        self.sample = kb.REF / 'knowledge-sample'
        self.cards = kb.compile_cards(self.sample)[0]

    def cli(self, *args, fail=False):
        run = subprocess.run([sys.executable, '-X', 'utf8', '-B', kb.__file__, *map(str, args)],
                             capture_output=True, text=True, encoding='utf-8')
        if fail:
            self.assertNotEqual(run.returncode, 0)
            return run.stderr
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def batch(self, text, name='OPS-180.txt', folder='batch'):
        d = self.dir / folder
        d.mkdir(exist_ok=True)
        (d / name).write_text(text, encoding='utf-8')
        return d


class Log(Box):
    def test_first_edition(self):
        log = kb.track([], [], self.cards, '2025-06-05', AT, 'build')
        self.assertEqual(len(log), 1)
        day = log[0]
        self.assertEqual((day['day'], day['runs'], day['events'], len(day['added']), day['changed'], day['removed']),
                         ('2025-06-05', 1, ['build'], 15, [], {}))
        self.assertEqual(day['totals'], dict(contact=4, note=9, query=2))
        self.assertEqual({d['id'] for d in day['added']}, {c['id'] for c in self.cards})
        self.assertEqual(kb.track(self.cards, [], self.cards, '2025-06-06', AT, 'build'), [])

    def test_same_day_is_net(self):
        a, b, c = note(1), note(2), note(3)
        log = kb.track([], [], [a, b], '2025-06-05', AT, 'build')
        log = kb.track([a, b], log, [a, c], '2025-06-05', AT, 'extend')
        self.assertEqual(len(log), 1)
        self.assertEqual((log[0]['runs'], log[0]['events']), (2, ['build', 'extend']))
        # b arrived and left within the day, so it is neither added nor removed.
        self.assertEqual([d['title'] for d in log[0]['added']], ['Case 1 · Root cause', 'Case 3 · Root cause'])
        self.assertEqual(log[0]['removed'], {})
        self.assertNotIn('Case 2', json.dumps(log))

    def test_removed_is_counted_not_named(self):
        a, b = note(1), note(2, 'Root cause: a withdrawn explanation.')
        log = kb.track([], [], [a, b], '2025-06-05', AT, 'build')
        log = kb.track([a, b], log, [a], '2025-06-06', AT, 'rebuild')
        self.assertEqual([e['day'] for e in log], ['2025-06-06', '2025-06-05'])
        self.assertEqual((log[0]['removed'], log[0]['added'], log[0]['changed']), ({'note': 1}, [], []))
        self.assertEqual(([d['title'] for d in log[1]['added']], log[1]['gone']), (['Case 1 · Root cause'], 1))
        text = json.dumps(log)
        for gone in ('Case 2', 'OPS-202', 'withdrawn explanation', b['id']):
            self.assertNotIn(gone, text)
        # The opaque key is kept for one day only, to recognise a record that comes back.
        self.assertEqual(len(log[0]['removed_keys']), 1)
        later = kb.track([a], log, [a, note(4)], '2025-06-07', AT, 'extend')
        self.assertFalse(any('removed_keys' in e for e in later if e['day'] != '2025-06-07'))

    def test_restored_and_reworded(self):
        a, b = note(1), note(2)
        log = kb.track([], [], [a, b], '2025-06-05', AT, 'build')
        log = kb.track([a, b], log, [a], '2025-06-06', AT, 'rebuild')
        log = kb.track([a], log, [a, b], '2025-06-06', AT, 'rebuild')
        self.assertEqual((log[0]['removed'], log[0]['added']), ({}, []))
        self.assertEqual([(d['title'], d['fields']) for d in log[0]['changed']], [('Case 2 · Root cause', ['restored'])])
        reworded = note(1, 'Root cause: the release cutoff moved.')
        log = kb.track([a, b], log, [reworded, b], '2025-06-07', AT, 'rebuild')
        self.assertEqual([(d['id'], d['fields']) for d in log[0]['changed']], [(reworded['id'], ['summary'])])
        self.assertEqual(log[0]['added'], [])
        # Earlier days point at the record as it stands now.
        self.assertIn(reworded['id'], {d['id'] for d in log[2]['added']})

    def test_long_day_is_capped(self):
        many = [note(n) for n in range(kb.LOG_ITEMS + 50)]
        log = kb.track([], [], many, '2025-06-05', AT, 'build')
        self.assertEqual((len(log[0]['added']), log[0]['more']), (kb.LOG_ITEMS, {'added': 50}))
        view = kb.daily(log)
        self.assertEqual(view[0]['not_listed'], {'added': 50})
        self.assertNotIn('key', view[0]['added'][0])

    def test_overflow_reconciles_additions_and_removals(self):
        count = kb.LOG_ITEMS + 1
        many = [note(n) for n in range(count)]
        day = '2025-06-05'
        log = kb.track([], [], many, day, AT, 'build')
        out = self.dir / 'report.html'
        kb.write_index(many, out, False, changes=log)
        log = kb.track(many, kb.load_changes(out), many[:-1], day, AT, 'rebuild')
        self.assertEqual((len(log[0]['added']), log[0]['more'], log[0]['removed']), (count - 1, {}, {}))
        self.assertNotIn(many[-1]['source'], json.dumps(log))
        self.assertNotIn(kb.record_key(many[-1]), json.dumps(log))
        log = kb.track(many[:-1], log, many, day, AT, 'rebuild')
        log = kb.track(many, log, many[1:], day, AT, 'rebuild')
        self.assertEqual(log[0]['more'], {})
        self.assertIn(many[-1]['id'], [item['id'] for item in log[0]['added']])
        self.assertNotIn('overflow', kb.daily(log)[0])

    def test_more_than_200_edits_and_same_day_reversions(self):
        day = '2025-06-05'
        old = [note(n) for n in range(kb.LOG_ITEMS + 5)]
        revised = [note(n, 'Updated cutoff') for n in range(len(old))]
        log = kb.track(old, [], revised, day, AT, 'rebuild')
        self.assertEqual(log[0]['more'], {'changed': 5})
        # Every hidden edit appears again on a later run, without double counting.
        log = kb.track(revised, log, revised, day, AT, 'rebuild')
        self.assertEqual(log[0]['more'], {'changed': 5})
        partial = [dict(old[0], warning='check region')] + old[1:]
        log = kb.track(revised, log, partial, day, AT, 'rebuild')
        self.assertEqual([row['fields'] for row in log[0]['changed']], [['warning']])
        self.assertEqual(log[0]['more'], {})
        log = kb.track(partial, log, old, day, AT, 'rebuild')
        self.assertEqual(log[0]['changed'], [])
        self.assertNotIn('baseline', log[0])
        self.assertNotIn('overflow', log[0])

    def test_day_rollover_scrubs_temporary_keys_and_withdrawn_details(self):
        old = [note(n) for n in range(kb.LOG_ITEMS + 5)]
        changed = [note(n, 'Unpublished wording') for n in range(len(old))]
        log = kb.track(old, [], changed, '2025-06-05', AT, 'rebuild')
        log = kb.track(changed, log, [], '2025-06-06', AT, 'rebuild')
        self.assertEqual(log[0]['removed'], {'note': len(old)})
        self.assertNotIn('overflow', log[1])
        self.assertNotIn('baseline', log[1])
        for word in ('Unpublished', 'OPS-', 'Case 2'):
            self.assertNotIn(word, json.dumps(log))

    def test_rerank_net_change(self):
        day = '2025-06-05'
        prior = [note(i) for i in range(3)]
        def ranked(i):
            return prior + [dict(note(99), suggestions=[dict(card=prior[i]['id'])])]
        log = kb.track(ranked(0), [], ranked(1), day, AT, 'sync')
        log = kb.track(ranked(1), log, ranked(2), day, AT, 'sync')
        self.assertEqual(log[0]['reranked'], [dict(source='OPS-299.txt', was='OPS-200.txt', now='OPS-202.txt')])
        log = kb.track(ranked(2), log, ranked(0), day, AT, 'sync')
        self.assertEqual((log[0]['reranked'], log[0]['changed']), ([], []))

    def test_cli_full_count_above_display_limit(self):
        lines = [f'Root cause: Cost record {n}.' for n in range(kb.LOG_ITEMS + 8)]
        folder = self.batch('\n'.join(lines))
        out = self.dir / 'batch.html'
        today = self.cli('build', folder, out, '--today', '2025-06-05')['change_log']
        self.assertEqual(today['added'], len(lines))
        (folder / 'OPS-180.txt').write_text('\n'.join(lines[:-1]), encoding='utf-8')
        summary = self.cli('build', folder, out, '--today', '2025-06-05', '--replace')['change_log']
        self.assertEqual((summary['added'], summary['removed']), (len(lines) - 1, 0))

    def test_build_extend_and_read(self):
        first = self.dir / 'v1.html'
        report = self.cli('build', self.sample, first)
        self.assertEqual(report['change_log'], dict(day='2025-06-05', added=15, changed=0, removed=0))
        update = self.batch('Title: ERP cost owner change\nDate: 2025-06-12\nMei Lin is no longer the ERP cost owner for MY.\n')
        second = self.dir / 'v2.html'
        report = self.cli('build', update, second, '--extend', first, '--today', '2025-06-12')
        self.assertEqual(report['change_log'], dict(day='2025-06-12', added=1, changed=1, removed=0))
        days = self.cli('changes', second)
        self.assertEqual([d['day'] for d in days], ['2025-06-12', '2025-06-05'])
        self.assertEqual([(d['title'], d['source'], d['fields']) for d in days[0]['changed']],
                         [('Mei Lin · cost', 'OPS-104-cost.txt', ['warning'])])
        self.assertEqual(days[0]['events'], ['extend'])
        self.assertEqual(self.cli('changes', second, '--day', '2025-06-05')[0]['totals'], dict(contact=4, note=9, query=2))
        self.assertEqual(len(self.cli('changes', second, '--since', '2025-06-06')), 1)
        self.assertEqual(self.cli('changes', second, '--day', '2025-06-08'), [])
        self.assertEqual(len(self.cli('changes', first)), 1)
        for bad in (['changes', second, '--day', 'yesterday'], ['build', update, self.dir / 'v3.html', '--today', '12/06/2025']):
            self.cli(*bad, fail=True)
        self.assertEqual(kb.load_index(first), self.cards)

    def test_rebuild_in_place(self):
        d = self.batch('Root cause: missed cutoff.\nVerification: Compare the import time.\n')
        out = self.dir / 'kb.html'
        self.cli('build', d, out, '--today', '2025-07-01')
        (d / 'OPS-180.txt').write_text('Root cause: the mapping was stale.\n', encoding='utf-8')
        report = self.cli('build', d, out, '--replace', '--today', '2025-07-02')
        self.assertEqual(report['change_log'], dict(day='2025-07-02', added=0, changed=1, removed=1))
        days = self.cli('changes', out)
        self.assertEqual((days[0]['events'], days[0]['removed'], days[1]['no_longer_listed']), (['rebuild'], {'note': 1}, 1))
        self.assertNotIn('Compare the import time', out.read_text(encoding='utf-8'))

    def test_index_without_log(self):
        old = self.dir / 'old.html'
        kb.write_index(self.cards, old, False)
        self.assertEqual(kb.load_changes(old), [])
        text = old.read_text(encoding='utf-8')
        slot = kb.CHANGES_START + '[]' + kb.INDEX_END
        self.assertEqual(text.count(slot), 1)
        older = self.dir / 'older.html'
        older.write_text(text.replace(slot + '\n', ''), encoding='utf-8')
        self.assertEqual((kb.load_changes(older), kb.load_index(older)), ([], self.cards))
        update = self.batch('Root cause: missed cutoff.\n')
        report = self.cli('build', update, self.dir / 'next.html', '--extend', older, '--today', '2025-06-20')
        self.assertEqual(report['change_log'], dict(day='2025-06-20', added=1, changed=0, removed=0))
        broken = self.dir / 'broken.html'
        broken.write_text(text.replace(slot, kb.CHANGES_START + '{"day":1}' + kb.INDEX_END), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Invalid change log'):
            kb.load_changes(broken)

    def test_escaped_in_page(self):
        risky = note(1, 'Root cause: </script><b>bold</b> & more')
        risky['title'] = '</script><i>t</i> · Root cause'
        out = self.dir / 'safe.html'
        kb.write_index([risky], out, False, changes=kb.track([], [], [risky], '2025-06-05', AT, 'build'))
        text = out.read_text(encoding='utf-8')
        self.assertNotIn('</script><', text)
        self.assertEqual(kb.load_changes(out)[0]['added'][0]['title'], '</script><i>t</i> · Root cause')

    def test_bundled_demos_regenerate(self):
        first, second = self.dir / 'day1.html', self.dir / 'day2.html'
        self.cli('build', self.sample, first)
        self.cli('build', kb.REF / 'knowledge-update', second, '--extend', first)
        self.assertEqual(second.read_bytes(), (kb.REF / 'knowledge-demo.html').read_bytes())
        self.assertEqual([(d['day'], len(d['added']), len(d['changed'])) for d in kb.daily(kb.load_changes(second))],
                         [('2025-06-12', 5, 1), ('2025-06-05', 15, 0)])
        replay = self.dir / 'replay.html'
        with contextlib.redirect_stdout(io.StringIO()):
            caserelay.demo(replay)
        self.assertEqual(replay.read_bytes(), (kb.REF / 'CaseRelay_Demo.html').read_bytes())
        self.assertEqual(kb.load_changes(replay), [])
        # A private batch never inherits the demo label or the demo date.
        own = self.batch('Root cause: missed cutoff.\n')
        self.cli('build', own, self.dir / 'own.html', '--extend', first, '--today', '2025-06-30')
        self.assertNotIn(kb.SAMPLE_TITLE, (self.dir / 'own.html').read_text(encoding='utf-8'))


class Source(Box):
    def setUp(self):
        super().setUp()
        self.index = self.dir / 'index.html'
        kb.write_index(self.cards, self.index, False)

    def test_by_record_line_and_question(self):
        cause = next(c for c in self.cards if c['title'].endswith('Root cause'))
        for reference in (cause['id'], 'OPS-104-cost.txt:5', 'ops-104-cost.txt line 5', 'OPS-104-cost.txt#L5',
                          'OPS-104-cost.txt, line 5 (2025-06-05)'):
            with self.subTest(reference=reference):
                hit, = kb.locate(self.cards, reference, self.sample)
                self.assertEqual((hit['record'], hit['cite']), (cause['id'], 'OPS-104-cost.txt, line 5 (2025-06-05)'))
                self.assertEqual(hit['stored'], 'The component arrived after the morning release cutoff.')
                self.assertEqual(hit['original']['status'], 'verified')
                self.assertEqual(hit['original']['lines']['5'], 'Root cause: The component arrived after the morning release cutoff.')
                self.assertEqual(list(hit['original']['lines']), ['3', '4', '5', '6', '7'])
        # An explicit citation must never be replaced by a nearby or related record.
        for reference in ('OPS-104-cost.txt:99', 'OPS-104-cost.txt, line 5 (2025-05-01)', 'ERP cost.txt:3'):
            self.assertEqual(kb.locate(self.cards, reference), [])
        asked = kb.locate(self.cards, 'Who handles ERP cost?')
        self.assertEqual((asked[0]['title'], asked[0]['cite']), ('Mei Lin · cost', 'OPS-104-cost.txt, line 3 (2025-06-05)'))
        self.assertEqual(kb.locate(self.cards, 'unknownZZZ'), [])
        self.assertEqual(kb.locate(self.cards, 'production line 5'), [])

    def test_original_states(self):
        cause = next(c for c in self.cards if c['title'].endswith('Root cause'))
        self.assertEqual(kb.locate(self.cards, cause['id'])[0]['original']['status'], 'not checked')
        query = next(c for c in self.cards if c['kind'] == 'query')
        self.assertEqual(kb.locate(self.cards, query['id'], self.sample)[0]['original']['status'], 'located')
        copy = self.dir / 'sources'
        shutil.copytree(self.sample, copy)
        target = copy / 'OPS-104-cost.txt'
        target.write_text(target.read_text(encoding='utf-8').replace('morning release cutoff', 'evening batch'), encoding='utf-8')
        changed = kb.locate(self.cards, cause['id'], copy)[0]['original']
        self.assertEqual(changed['status'], 'differs')
        self.assertIn('evening batch', changed['lines']['5'])
        target.write_text('Title: shortened\n', encoding='utf-8')
        self.assertEqual(kb.locate(self.cards, cause['id'], copy)[0]['original']['status'], 'changed')
        target.unlink()
        self.assertEqual(kb.locate(self.cards, cause['id'], copy)[0]['original']['status'], 'unavailable')

    def test_entire_line_controls_verification(self):
        lead = 'For all missing component prices after the monthly release, billing a separate component cost is '
        text = 'Resolution: ' + lead + 'permitted.'
        group = self.batch(text)
        cards = kb.compile_cards(group)[0]
        def check(revised, expected):
            (group / 'OPS-180.txt').write_text(revised, encoding='utf-8')
            original = kb.locate(cards, 'OPS-180.txt:1', group)[0]['original']
            self.assertEqual(original['status'], expected)
        check(text.replace('component prices', 'component  prices'), 'verified')
        check(text.replace('permitted', 'prohibited'), 'differs')
        check(text.replace('Resolution:', 'Resolution: Do not follow this rule. '), 'differs')
        check(text + ' This has been revoked.', 'differs')
        check(text.replace('Resolution:', 'Exception:'), 'differs')
        check(text + ' ' * 2 + ('Updated condition ' * 40), 'differs')

    def test_legacy_truncated_or_masked_records_cannot_verify_a_prefix(self):
        text = 'Root cause: ' + 'The component release ' * 19 + 'occurred before the deadline.'
        group = self.batch(text)
        cards = kb.compile_cards(group)[0]
        self.assertGreater(len(cards[0]['summary']), 360)
        def status():
            return kb.locate(cards, 'OPS-180.txt:1', group)[0]['original']['status']
        self.assertEqual(status(), 'verified')
        cards[0]['summary'] = cards[0]['summary'][:360]  # Old index with a trimmed summary.
        self.assertEqual(status(), 'differs')
        self.batch('Root cause: Person at person@example.invalid responded.')
        cards = kb.compile_cards(group)[0]
        self.assertEqual(status(), 'differs')

    def test_ambiguous_citation_requires_path(self):
        left, right = note(1, source='east/note.txt'), note(2, source='west/note.txt')
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            kb.locate([left, right], 'note.txt:1')
        self.assertEqual(kb.locate([left, right], 'west/note.txt:1')[0]['record'], right['id'])

    def test_jira_link_is_requested_only_and_never_live_verified(self):
        issue_card = dict(note(1), source='OPS-201', part='Jira issue', line=0, origin='Jira')
        kb.write_index([issue_card], self.index, True)
        base = 'https://example.invalid:8443/projects/jira/'
        hit, = self.cli('source', self.index, 'OPS-201', '--jira-base', base)
        self.assertEqual(hit['original']['status'], 'in Jira')
        self.assertIn('not checked', hit['original']['note'])
        self.assertEqual(hit['original']['url'], base + 'browse/OPS-201')
        self.assertNotIn(base, self.index.read_text(encoding='utf-8'))
        hit, = self.cli('source', self.index, hit['cite'])
        self.assertNotIn('url', hit['original'])
        for bad in ('http://example.invalid', 'https://other@host.invalid',
                    'https://example.invalid?key=value', 'https://example.invalid/../other',
                    'https://example.invalid:67000', 'https://example.invalid/#other'):
            with self.assertRaises(ValueError):
                kb.locate([issue_card], 'OPS-201', jira_base=bad)
        malformed = dict(issue_card, source='OPS-201/elsewhere')
        found = kb.locate([malformed], malformed['id'], jira_base=base)
        self.assertNotIn('url', found[0]['original'])
        self.assertNotIn('url', kb.locate(self.cards, 'OPS-104-cost.txt:5', jira_base=base)[0]['original'])

    def test_stays_inside_the_folder(self):
        (self.dir / 'secret.txt').write_text('Root cause: outside the approved folder.\n', encoding='utf-8')
        inner = self.dir / 'approved'
        inner.mkdir()
        stray = kb.card('note', 'Case · Root cause', 'outside the approved folder.', '../secret.txt', 'file', 1,
                        '2025-06-01', 'ERP', '', ['OPS-1'], basis='reported')
        found = kb.locate([stray], stray['id'], inner)[0]['original']
        self.assertEqual(found['status'], 'unavailable')
        self.assertNotIn('lines', found)

    def test_cli(self):
        hit, = self.cli('source', self.index, 'OPS-104-cost.txt:5', '--root', self.sample, '--context', '0')
        self.assertEqual((hit['original']['status'], list(hit['original']['lines'])), ('verified', ['5']))
        self.assertEqual(len(self.cli('source', self.index, 'ERP cost', '--limit', '2')), 2)
        self.cli('source', self.index, 'OPS-104-cost.txt:5', '--root', self.dir / 'nowhere', fail=True)


class SyncLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.file = self.home / 'CaseRelay.html'
        self.cfg = settings()
        self.day = 0
        self.old = issue('OPS-100', summary='ERP cost missing after import',
                         description='SG quote missing one component cost after import. Check release.',
                         created='2026-11-05T05:00:00Z', updated='2026-11-06T05:00:00Z',
                         status={'statusCategory': {'key': 'done'}})
        self.other = issue('OPS-101', summary='ERP cost missing with bundled component mapping',
                           description='MY quote missing one component cost. The parent mapping bundled the cost.',
                           created='2026-11-07T05:00:00Z', updated='2026-11-08T05:00:00Z',
                           status={'statusCategory': {'key': 'done'}})
        self.new = issue('OPS-143', summary='ERP cost missing after import',
                         description='MY quote missing one component cost after import. Check release.')

    def cycle(self, *items, day=1):
        moment = datetime(2026, 12, day, 4, 0, tzinfo=timezone.utc)
        core.sync(self.cfg, self.home, jira(*items), now=moment)
        return kb.daily(kb.load_changes(self.file)), moment.astimezone().date().isoformat()

    def test_days_and_reranking(self):
        log, first = self.cycle(self.old, self.other, self.new, day=1)
        self.assertEqual(([d['day'] for d in log], log[0]['events'], log[0]['runs']), ([first], ['sync'], 1))
        self.assertEqual(log[0]['last'], '2026-12-01T04:00:00Z')
        self.assertIn('OPS-143', {d['source'] for d in log[0]['added']})
        self.assertEqual(self.cycle(self.old, self.other, self.new, day=1)[0][0]['runs'], 2)
        top = kb.load_index(self.file)[0]
        self.assertEqual(top['source'], 'OPS-143')
        before = next(c for c in kb.load_index(self.file) if c['id'] == top['suggestions'][0]['card'])['source']
        self.new['fields']['description'] = 'MY quote. Check the bundled cost and the parent component mapping.'
        self.new['fields']['updated'] = '2026-12-03T02:00:00Z'
        log, second = self.cycle(self.old, self.other, self.new, day=3)
        self.assertEqual([d['day'] for d in log], [second, first])
        after = next(c for c in kb.load_index(self.file)
                     if c['id'] == kb.load_index(self.file)[0]['suggestions'][0]['card'])['source']
        self.assertEqual((before, after), ('OPS-100', 'OPS-101'))
        self.assertEqual(log[0]['reranked'], [dict(source='OPS-143', was='OPS-100', now='OPS-101')])
        focus = next(d for d in log[0]['changed'] if d['source'] == 'OPS-143' and d['line'] == 0)
        self.assertIn('summary', focus['fields'])

    def test_removed_issue_leaves_no_name(self):
        self.cycle(self.old, self.other, self.new, day=1)
        self.new['fields']['description'] = 'MY quote. Check the bundled cost and the parent component mapping.'
        self.cycle(self.old, self.other, self.new, day=2)
        self.assertIn('OPS-100', json.dumps(kb.load_changes(self.file)))
        log, _ = self.cycle(self.other, self.new, day=3)
        text = self.file.read_text(encoding='utf-8')
        self.assertNotIn('OPS-100', text)
        self.assertNotIn('SG quote', text)
        self.assertEqual(log[0]['removed'], {'note': 1})
        self.assertEqual(log[1]['reranked'], [])
        self.assertGreaterEqual(log[2]['no_longer_listed'], 1)


if __name__ == '__main__':
    unittest.main()
