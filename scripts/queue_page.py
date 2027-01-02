"""Read-only, paged view of an authorized Jira snapshot.

The browser gets only fields used in the ticket list. Search and sorting run
over the complete snapshot. A separate request opens the selected evidence.
"""
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

import feedback_queue
import knowledge as kb
import learning
import localize
import tagging

MIN_TICKETS = 100
COLUMNS = ('key', 'priority', 'summary', 'status', 'assignee', 'updated', 'files')
PRIORITIES = {
    name: rank for rank, group in enumerate((
        '0 1 p0 p1 highest critical blocker 最高 紧急 严重',
        '2 p2 high major 高', '3 p3 medium normal 中 一般',
        '4 p4 low minor 低', '5 p5 lowest trivial 最低'))
    for name in group.split()
}


def _options(payload):
    if not isinstance(payload, dict):
        raise ValueError('Provide ticket queue options.')
    opts = dict(q='', owner='', label='', status='all', sort='updated',
                direction=-1, page=1, size=10, days=3, lang='en')
    for key, default in opts.items():
        value = payload.get(key, default)
        if type(value) is not type(default) or (isinstance(value, str) and len(value) > 1500):
            raise ValueError('Check the ticket queue filters.')
        opts[key] = value
    if (opts['size'] not in (10, 25, 50) or opts['days'] not in (1, 3, 7, 14)
            or opts['status'] not in ('all', 'open', 'resolved') or opts['direction'] not in (1, -1)
            or opts['lang'] not in ('en', 'zh') or opts['sort'] not in COLUMNS):
        raise ValueError('Choose a valid ticket filter, page size and sort order.')
    return opts


def _awaiting(db):
    """Count only. Avoid loading past editions, private messages or user details."""
    reports = feedback_queue.exists(db)
    try:
        count = db.execute("SELECT COUNT(*) FROM cases WHERE json_extract(body, '$.draft.status')"
                           " NOT IN ('applied','rejected','stale')").fetchone()[0]
        if reports:
            count += db.execute("SELECT COUNT(*) FROM user_feedback WHERE json_extract(body, '$.status')"
                                " = 'new'").fetchone()[0]
        return count
    except sqlite3.OperationalError as exc:
        if 'no such function' not in str(exc).lower():
            raise
        # Older SQLite builds may omit the JSON extension.
        count = sum(json.loads(raw)['draft']['status'] not in ('applied', 'rejected', 'stale')
                    for raw, in db.execute('SELECT body FROM cases'))
        if reports:
            count += sum(json.loads(raw)['status'] == 'new'
                         for raw, in db.execute('SELECT body FROM user_feedback'))
        return count


def _natural(value):
    """Stable natural order for issue keys, case-insensitive labels and display names."""
    word = ''.join(c for c in unicodedata.normalize('NFD', value.casefold())
                   if not unicodedata.combining(c))
    return tuple(int(s) if i % 2 else s for i, s in enumerate(re.split(r'([0-9]+)', word)))


def _utc(value):
    if not value or not re.fullmatch(r'\d{4}-\d\d-\d\d(?:T.+Z)?', value):
        return None
    try:
        return datetime.fromisoformat(value.removesuffix('Z'))
    except ValueError:
        return None


def _sort(row, column):
    if column == 'updated':
        return _utc(row.get('updated') or row.get('date'))
    if column == 'files':
        files = row.get('attachments')
        if files is None or (not files and row.get('attachments_enabled') is False):
            return None
        return len(files)
    if column == 'priority':
        p = (row.get(column) or '').strip()
        return (PRIORITIES.get(p.casefold(), 5), _natural(p)) if p else None
    if column == 'status':
        value = row.get('status_name') or row['status']
    else:
        value = row.get('title' if column == 'summary' else column)
    return _natural(value) if value else None


def _project(ticket, translated, labels):
    row = {key: ticket[key] for key in ('key', 'status', 'status_name', 'priority', 'assignee',
           'unassigned', 'issue_type', 'updated', 'date', 'jira_labels', 'attachments_enabled')
           if key in ticket}
    row.update(title=translated['title'], labels=[dict(name=name) for name in labels])
    if isinstance(ticket.get('attachments'), list):
        row['attachments'] = [dict(name=f['name']) for f in ticket['attachments']]
    return row


def _paginate(tickets, opts, rules, as_of, awaiting):
    # Use only bundled phrase translations on queue screens, never a model.
    titles = [dict(key=t['key'], title=t['title'], summary=t['summary']) for t in tickets]
    displayed = localize.render(dict(tickets=titles, drafts=[], wiki=[]), opts['lang'])['tickets']
    metrics = dict(open=0, unassigned=0, quiet=0, touched=0)
    counts = dict(all=0, open=0, resolved=0)
    owners, labels = set(), set()
    matches, missing = [], []
    words = opts['q'].lower().split()
    stamp = _utc(as_of)
    for t, text in zip(tickets, displayed):
        active = t['status'] == 'open'
        update = _utc(t.get('updated'))
        age = (stamp.date() - update.date()).days if stamp and update else None
        metrics['open'] += active
        metrics['unassigned'] += active and t.get('unassigned') is True and not t.get('assignee')
        metrics['quiet'] += active and age is not None and age >= opts['days']
        metrics['touched'] += age == 0
        owner = '@' + t['assignee'] if t.get('assignee') else '!' if t.get('unassigned') else '?'
        suggested = [label['name'] for label in tagging.classify(t, rules)]
        names = list(t.get('jira_labels', [])) + suggested
        owners.add(owner)
        labels.update(names)
        if (opts['owner'] and opts['owner'] != owner) or (opts['label'] and opts['label'] not in names):
            continue
        if words:
            fields = [t.get(k) or '' for k in ('key', 'title', 'summary', 'status',
                      'status_name', 'assignee', 'issue_type', 'priority')]
            fields.extend((text['title'], text['summary'], *names))
            fields.extend(f['name'] for f in t.get('attachments', []))
            searchable = ' '.join(fields).lower()
            if not all(w in searchable for w in words):
                continue
        counts['all'] += 1
        counts[t['status']] += 1
        if opts['status'] != 'all' and t['status'] != opts['status']:
            continue
        row = _project(t, text, suggested)
        value = _sort(row, opts['sort'])
        if value is None:
            missing.append(row)
        else:
            matches.append((value, row))
    matches.sort(key=lambda pair: pair[0], reverse=opts['direction'] == -1)
    rows = [row for _, row in matches] + missing
    size = opts['size']
    page = max(1, min(opts['page'], (len(rows) + size - 1) // size))
    start = (page - 1) * size
    info = dict(total=len(tickets), counts=counts, owners=sorted(owners, key=_natural),
                labels=sorted(labels, key=_natural), page=page, metrics=metrics, awaiting=awaiting)
    return rows[start:start+size], info


def read(home, actor, reviewer, payload, *, marker=None):
    """Return a small list response or None to keep the full small-profile desk."""
    opts = _options(payload)
    with learning.transaction(home) as db:
        meta = db.execute('SELECT snapshot,as_of FROM meta WHERE id=1').fetchone()
        view = kb.load_index(Path(home) / 'CaseRelay.html')
        if not meta or meta[0] != learning.signature(view):
            raise ValueError('The workspace snapshot changed. Run another complete sync.')
        if sum(1 for c in view if c.get('part') == 'Jira issue' and c.get('received')) < MIN_TICKETS:
            return None
        awaiting = _awaiting(db) if reviewer else 0
        state = dict(actor=actor, reviewer=reviewer, as_of=meta[1], wiki=[], drafts=[],
                     submissions=[], log=[], pricers=[])
        if marker is not None:
            state['marker'] = marker(db, actor, reviewer)
    # Release the SQLite read lock before text classification and sorting.
    state['tickets'], state['queue_page'] = _paginate(
        learning.tickets_from(view), opts, tagging.policy(home), meta[1], awaiting)
    return state
