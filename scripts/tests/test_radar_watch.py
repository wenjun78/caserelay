"""No server or real feed. Use a temporary folder and synthetic morning exports."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import radar_watch as watch

DAY = '2025-06-30'
SAMPLE = (Path(__file__).resolve().parents[2] / 'references/radar-example.csv').read_bytes()


class RadarWatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / 'private-export.csv'
        self.target = Path(tmp.name) / 'report.json'
        self.source.write_bytes(SAMPLE)

    def check(self, day=DAY):
        return watch.check(self.source, self.target, day)

    def cli(self, mode, *flags):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = watch.main([mode, str(self.source), str(self.target), *flags])
        log = out.getvalue() + err.getvalue()
        self.assertNotIn('private-export', log)
        self.assertNotIn(str(self.target), log)
        return code, log

    def test_once_silent_category_under_a_normal_total(self):
        self.assertEqual(self.check(), dict(as_of=DAY, total=3, covered=2, paused=1,
                                            missing=0, unfinished=0, silent=1))
        data = json.loads(self.target.read_bytes())
        self.assertEqual(data['overall']['count'], 40)
        self.assertEqual(data['overall']['status'], 'normal')
        self.assertEqual([r['category'] for r in data['slices'] if r['status'] == 'silent'], ['laptops'])
        self.assertNotIn(str(self.source), str(data))

    def test_gaps_are_not_zeros(self):
        self.source.write_bytes(SAMPLE.replace(b'laptops,0,complete', b'laptops,,pending'))
        summary = self.check()
        self.assertEqual((summary['covered'], summary['unfinished'], summary['silent']), (1, 1, 0))
        summary = self.check('2025-07-01')
        self.assertEqual((summary['covered'], summary['missing'], summary['silent']), (0, 3, 0))
        self.assertIsNone(json.loads(self.target.read_bytes())['overall']['count'])

    def test_restarts_and_touching_a_file_do_not_repeat_the_same_calculation(self):
        self.check()
        original = self.target.stat().st_mtime_ns
        self.source.write_bytes(SAMPLE)
        with patch.object(watch.radar, 'report', wraps=watch.radar.report) as compute:
            self.assertIsNone(self.check())
            self.assertEqual(self.target.stat().st_mtime_ns, original)
            compute.assert_not_called()
            self.source.write_bytes(SAMPLE.replace(b'laptops,0,complete', b'laptops,2,complete'))
            self.assertEqual(self.check()['silent'], 0)
            compute.assert_called_once()

    def test_invalid_inputs_or_failed_publish_leave_last_report(self):
        self.check()
        before = self.target.read_bytes()
        for bad in (b'', b'\xff', SAMPLE + SAMPLE, b'broken export'):
            self.source.write_bytes(bad)
            self.assertEqual(self.cli('once', '--as-of', DAY)[0], 1)
            self.assertEqual(self.target.read_bytes(), before)
        self.source.write_bytes(SAMPLE)
        with patch.object(watch.os, 'replace', side_effect=OSError):
            self.assertEqual(self.cli('once', '--as-of', '2025-07-01')[0], 1)
        self.assertEqual(self.target.read_bytes(), before)
        self.assertEqual(set(self.target.parent.iterdir()), {self.source, self.target})

    def test_bounds_and_dedicated_destination(self):
        with self.assertRaises(ValueError):
            self.check(date.today().isoformat())
        with patch.object(watch, 'MAX_INPUT', 2), self.assertRaises(ValueError):
            self.check()
        with patch.object(watch, 'MAX_LINES', 2), self.assertRaises(ValueError):
            self.check()
        self.target.write_bytes(b'{"unrelated":true}')
        with self.assertRaises(ValueError):
            self.check()
        self.assertEqual(self.target.read_bytes(), b'{"unrelated":true}')
        with self.assertRaises(ValueError):
            watch.check(self.source, self.source, DAY)
        self.assertEqual(self.source.read_bytes(), SAMPLE)
        for mode, flags in (('watch', ('--interval-minutes', '0')), ('watch', ('--as-of', DAY)),
                            ('once', ('--interval-minutes', '10'))):
            with self.assertRaises(SystemExit):
                self.cli(mode, *flags)

    def test_watch_skips_unchanged_csv_and_rechecks_after_midnight(self):
        day = date(2025, 7, 1)
        with patch.object(watch, 'date') as calendar, patch.object(watch.time, 'sleep') as sleep, \
                patch.object(watch.radar, 'report', wraps=watch.radar.report) as compute:
            calendar.today.side_effect = [day, day, date(2025, 7, 2)]
            sleep.side_effect = [None, None, KeyboardInterrupt()]
            code, log = self.cli('watch', '--interval-minutes', '5')
            self.assertEqual(code, 0)
            self.assertEqual(compute.call_count, 2)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [300] * 3)
            self.assertEqual([json.loads(line)['missing'] for line in log.splitlines()], [0, 3])

    def test_watch_recovers_after_a_bad_snapshot_without_repeated_errors(self):
        self.source.write_bytes(b'bad')
        steps = iter([1, 2, 3])

        def tick(seconds):
            step = next(steps)
            if step == 2:
                self.source.write_bytes(SAMPLE)
            if step == 3:
                raise KeyboardInterrupt

        with patch.object(watch, 'date') as calendar, patch.object(watch.time, 'sleep', tick):
            calendar.today.return_value = date(2025, 7, 1)
            code, log = self.cli('watch')
        self.assertEqual(code, 0)
        self.assertEqual(log.count('check failed'), 1)
        self.assertEqual(json.loads(self.target.read_bytes())['coverage']['silent'], 1)


if __name__ == '__main__':
    unittest.main()
