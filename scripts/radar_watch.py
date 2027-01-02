"""Check a private daily CSV once or on a local timer. Only closed days are eligible."""
import argparse
import csv
from datetime import date, timedelta
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import radar

MAX_INPUT = 8 * 1024 * 1024
MAX_OUTPUT = 16 * 1024 * 1024
MAX_LINES = 20_001
FORMAT = 'caserelay-radar-watch-v1'


def _stamp(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Choose a regular local file.')
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _read(path, limit):
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('File exceeds the size limit.')
    return raw


def _publish(path, report):
    data = json.dumps(report, ensure_ascii=False, indent=2).encode()
    if len(data) > MAX_OUTPUT:
        raise ValueError('Report exceeds the size limit.')
    out = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def check(source, target, day=None, cache=None):
    """Return the new coverage summary, or None for an unchanged day and export."""
    today = date.today()
    cutoff = radar.day(day) if day is not None else today - timedelta(days=1)
    if cutoff >= today:
        raise ValueError('Select a completed reporting day.')
    source, target = Path(source), Path(target)
    if (source.suffix.lower() != '.csv' or target.suffix.lower() != '.json' or target.is_symlink()
            or (target.exists() and target.samefile(source))):
        raise ValueError('Choose separate local CSV and JSON files.')
    original = _stamp(source)
    previous = _stamp(target) if target.exists() else None
    key = (cutoff, original, previous)
    cache = {} if cache is None else cache
    if cache.get('last') == key:
        return None
    raw = _read(source, MAX_INPUT)
    fingerprint = hashlib.sha256(raw).hexdigest()
    if previous:
        old = json.loads(_read(target, MAX_OUTPUT))
        if not isinstance(old, dict) or old.get('format') != FORMAT:
            raise ValueError('Use a dedicated report path.')
        if old.get('as_of') == cutoff.isoformat() and old.get('input_sha256') == fingerprint:
            cache['last'] = key
            return None
    try:
        text = raw.decode('utf-8-sig')
        if len(text.splitlines()) > MAX_LINES:
            raise ValueError('Too many CSV lines.')
        report = radar.report(io.StringIO(text, newline=''), cutoff)
    except (ValueError, csv.Error, OverflowError):
        cache['last'] = key  # Do not repeatedly parse the same malformed snapshot.
        raise
    rows = report['slices']
    coverage = dict(total=len(rows),
                    covered=sum(r['state'] == 'complete' for r in rows),
                    missing=sum(r['state'] == 'missing' for r in rows),
                    unfinished=sum(r['state'] in radar.OPEN for r in rows),
                    paused=sum(r['state'] in radar.PAUSED for r in rows),
                    silent=sum(r['status'] == 'silent' for r in rows))
    report.update(format=FORMAT, input_sha256=fingerprint, coverage=coverage)
    if _stamp(source) != original or (_stamp(target) if target.exists() else None) != previous:
        raise ValueError('The files changed during the check.')
    _publish(target, report)
    cache['last'] = cutoff, original, _stamp(target)
    return dict(as_of=report['as_of'], **coverage)


class _Arguments(argparse.ArgumentParser):
    def error(self, message):
        # argparse otherwise echoes invalid input, which can contain a private path.
        super().error('Check the mode, paths and options. See --help.')


def main(argv=None):
    parser = _Arguments(description=__doc__, allow_abbrev=False)
    parser.add_argument('mode', choices=('once', 'watch'))
    parser.add_argument('source', metavar='INPUT.csv')
    parser.add_argument('output', metavar='REPORT.json')
    parser.add_argument('--as-of', help='once only, YYYY-MM-DD. Default is yesterday on the host calendar.')
    parser.add_argument('--interval-minutes', type=int, help='watch only, 1 to 1440. Default is 15.')
    args = parser.parse_args(argv)
    once = args.mode == 'once'
    if (args.as_of is not None and not once) or (args.interval_minutes is not None
                                                and (once or not 1 <= args.interval_minutes <= 1440)):
        parser.error('Invalid options for this mode.')
    cache = {}
    try:
        while True:
            try:
                summary = check(args.source, args.output, args.as_of, cache)
                if summary:
                    print(json.dumps(summary), flush=True)
                elif once:
                    print('Unchanged.')
            except (ValueError, csv.Error, OSError, OverflowError, RecursionError):
                print('Radar check failed. Verify the local files and reporting date.', file=sys.stderr, flush=True)
                if once:
                    return 1
            if once:
                return 0
            time.sleep((args.interval_minutes or 15) * 60)
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main())
