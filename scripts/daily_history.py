"""Aggregate UTC queue counts within the successful Jira checkpoint transaction."""
from contextlib import closing
import csv
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3

DATABASE = 'relay-jira.sqlite3'
DAYS = 90
THRESHOLD = 3
COUNTS = ('open', 'assigned', 'unassigned', 'no_update', 'no_worklog',
          'unknown_worklog', 'new_today', 'updated_today', 'resolved')
COLUMNS = ('day', 'as_of', *COUNTS)


def summarize(rows, as_of):
    """Mirror Daily's three-day filter, including the distinction between empty and unknown."""
    day = date.fromisoformat(as_of[:10])
    counts = dict.fromkeys(COUNTS, 0)
    for row in rows:
        created = date.fromisoformat(row['when'][:10])
        updated = date.fromisoformat(row['updated'][:10])
        counts['new_today'] += created == day
        counts['updated_today'] += updated == day
        if row['status'] == 'resolved':
            counts['resolved'] += 1
            continue
        counts['open'] += 1
        counts['assigned'] += row.get('status_name', '').strip().casefold() in ('assigned', '已指派', '已分配')
        counts['unassigned'] += row.get('unassigned') is True and not row.get('assignee')
        counts['no_update'] += (day - updated).days >= THRESHOLD
        log = row.get('worklog', {})
        if log.get('coverage') == 'complete' and 'last_day' in log:
            last = created if log['last_day'] is None else date.fromisoformat(log['last_day'])
            if created <= last <= day:
                counts['no_worklog'] += (day - last).days >= THRESHOLD
                continue
        counts['unknown_worklog'] += 1
    if counts['open'] and counts['unknown_worklog'] == counts['open']:
        counts['no_worklog'] = None
    return dict(day=day.isoformat(), as_of=as_of, **counts)


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_queue'").fetchone()


def checkpoint(db, rows, as_of, enabled):
    """Only dates and counts survive. Disabled mode removes old aggregates on the next sync."""
    if enabled is not True:
        if _exists(db):
            db.execute('DROP TABLE daily_queue')
        return
    data = summarize(rows, as_of)
    first_day = date.fromisoformat(data['day']) - timedelta(days=DAYS - 1)
    db.execute('CREATE TABLE IF NOT EXISTS daily_queue (day TEXT PRIMARY KEY, as_of TEXT, ' +
               ', '.join(field + ' INTEGER' for field in COUNTS) + ')')
    db.execute('DELETE FROM daily_queue WHERE day < ? OR day > ?', (first_day.isoformat(), data['day']))
    db.execute('INSERT OR REPLACE INTO daily_queue VALUES (' + ','.join(':' + field for field in COLUMNS) + ')', data)


def read(home, as_of=None):
    """Read without creating a profile. Avoid displaying a trend against a different live snapshot."""
    path = Path(home) / DATABASE
    if not path.is_file() or path.is_symlink():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        if not _exists(db):
            return []
        series = [dict(zip(COLUMNS, row)) for row in db.execute(
            'SELECT ' + ','.join(COLUMNS) + ' FROM daily_queue ORDER BY day LIMIT ?', (DAYS + 1,))]
    if len(series) > DAYS:
        raise ValueError('Invalid daily history range.')
    for row in series:
        # Keep even an edited checkpoint from leaking arbitrary fields into CSV or JSON.
        stamp = datetime.strptime(row['as_of'], '%Y-%m-%dT%H:%M:%SZ')
        if row['day'] != stamp.date().isoformat() or row['as_of'] != stamp.isoformat() + 'Z':
            raise ValueError('Invalid daily history timestamp.')
        for field in COUNTS:
            value = row[field]
            if field == 'no_worklog' and value is None:
                continue
            if type(value) is not int or not 0 <= value <= 10000:
                raise ValueError('Invalid daily history count.')
    if as_of is not None and series and series[-1]['as_of'] != as_of:
        return []
    return series


def export(home, output, fmt):
    """Write only the aggregate time series to the caller's stream."""
    series = read(home)
    if not series:
        raise ValueError('No daily snapshots. Enable daily_history and run a successful sync.')
    if fmt == 'csv':
        writer = csv.DictWriter(output, fieldnames=COLUMNS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(series)
    elif fmt == 'json':
        print(json.dumps(series, indent=2), file=output)
    else:
        raise ValueError('Use CSV or JSON for daily history.')
