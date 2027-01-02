"""Local evidence extraction and ranking from a complete Jira snapshot."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

import daily_history
import jira_read
import attachments
import investigation
import routing
import learning
import knowledge as kb
import similarity

SQL = re.compile(r'(?i)(?:\b(?:select|insert into|delete from|drop table|update\s+\S+\s+set|create table|alter table|merge into)\b|^\s*(?:where|union|join|group by|order by|from|set|and|or)\b|[\x27\x22].*[\x27\x22])')
SENSITIVE = re.compile(r'(?i)(authorization\s*[:=]|passcode|token\s*[:=]|client_secret|-----BEGIN|jdbc:|://|[A-Za-z0-9_-]{60,})')
DATABASE = daily_history.DATABASE


def safe(line, length=250):
    if not line or kb.SKIP.search(line) or SENSITIVE.search(line):
        return ''
    return kb.scrub(line, length)


def _evidence(row, lines, day, subject):
    """A signature in the issue description must not mask later comments."""
    ranges = row.get('comment_ranges', [])
    stop = ranges[0]['line'] - 1 if ranges else len(lines)
    cards = kb.from_source(row['source'], 'Jira issue', '\n'.join(lines[:stop]), day, subject)
    for ref in ranges:
        start = ref['line'] - 1
        body = '\n'.join(lines[start:ref['last']])
        for card in kb.from_source(row['source'], 'Jira issue', body, ref['date'][:10], subject):
            # Card identity includes the date and full issue line number.
            card['line'] += start
            del card['id']
            cards.append(kb.card(**card))
    return cards


def summarize(row, track_evidence=False):
    """Keep short reported evidence. Do not store the full API response."""
    if row['status'] not in ('open', 'resolved') or row['id'] != 'jira:' + row['source']:
        raise ValueError('A Jira issue is required.')
    live = 'comment_coverage' in row
    subject = '' if live and investigation.sensitive(row['title']) else safe(row['title'])
    subject = subject or 'Restricted subject'
    title = row['source'] + ' · ' + subject
    part = 'Jira issue'
    text = row['text']
    if len(text) > 2_000_000:
        raise ValueError('Oversized source text.')
    tickets = kb.uniq(row['tickets'] + [t.upper() for t in kb.CASE.findall(title)])
    systems = kb.uniq(x.upper() for x in kb.SYS.findall(subject))
    system = systems[0] if len(systems) == 1 else ''
    day = row['updated'][:10]
    lines = ['' if SENSITIVE.search(line) or kb.SKIP.search(line)
             or live and investigation.sensitive(line) else line
             for line in text.splitlines()]
    # Imported replay fixtures retain their original shape. Only authenticated
    # Jira-shaped inputs provide comment coverage and literal label metadata.
    details, dates = None, {}
    if live:
        details, dates = investigation.extract(row, lines)
    cleaned = '\n'.join(lines)
    evidence = _evidence(row, lines, day, subject)
    preview = []
    extras = 0
    for n, line in enumerate(lines, 1):
        clean = safe(line, 240)
        if not clean or SQL.search(clean) or re.match(r'(?i)^(?:hello|hi|thanks|dear|best regards|regards|--)(?:\W|$)', clean):
            continue
        if len(preview) < 3 and n not in dates and line != 'Reported in a Jira comment':
            preview.append(clean)
        if kb.ATTR.fullmatch(line.strip()):
            continue
        targeted = details is not None and (investigation.role(line) or n in dates and investigation.outcome(line))
        ordinary = len(evidence) < 14 and any(rx.search(clean) for _, rx in kb.CUES)
        if ordinary or targeted and extras < 36:
            extras += int(not ordinary)
            evidence.append(kb.card(
                'note', subject + ' · Review', clean, row['source'], part, n,
                dates.get(n, day)[:10], system, '', tickets,
                basis='candidate', warning='Check the Jira issue before promoting this claim.'))
    curated = []
    for c in evidence:
        if SENSITIVE.search(c['summary']) or SENSITIVE.search(c['title']):
            continue
        if c['kind'] == 'note' and SQL.search(c['summary']):
            continue
        c['tickets'] = kb.uniq(tickets + c['tickets'])
        c['origin'] = 'Jira'
        curated.append(c)
    brief = kb.scrub(' '.join(preview), 420) or 'Consult the original issue for the full details.'
    focus = kb.card(
        'note', title, brief, row['source'], part, 0, day, system, '', tickets,
        basis=row['status'], origin='Jira', path=(system or 'Triage') + ' / Incidents',
        received=row['when'], changed=row['updated'])
    matchtext = ' '.join([brief]
                         + [c['summary'] for c in curated if c['kind'] == 'note']
                         + [t for c in curated for t in c['tables']])
    record = {k: row[k] for k in ['id', 'source', 'when', 'updated', 'status']}
    record.update(title=title, text=matchtext[:2200], tickets=tickets)
    packet = dict(record=record, focus=focus, evidence=curated)
    if details is not None:
        focus.update(investigation=details, jira_labels=row['jira_labels'])
        for name in ('priority','status_name','issue_type','assignee'):
            focus[name]=row.get(name,'')
        for name in ('unassigned', 'worklog'):
            if name in row:
                focus[name] = row[name]
        if 'attachments' in row:
            focus['attachments_enabled']=True
            focus['reader_version']=row.get('reader_version')
            focus['attachments']=[{k:v for k,v in f.items() if not k.startswith('_')} for f in row['attachments']]
            # File text can supply search clues. It never creates an approved fact.
            hints=' '.join(e['text'] for f in focus['attachments'] for e in f.get('excerpts',[]))
            if hints:
                record['text']=record['text'][:1750]+' '+hints[:448]
    # Detect changed source wording even beyond the short index preview.
    if track_evidence and row["status"] == "resolved":
        focus['evidence_digest'] = sha256(cleaned.encode('utf-8')).hexdigest()
    if 'routing' in row:
        packet = routing.enrich(packet, row)
    # Do not treat a duplicate, cancellation or rejected ticket as a solution.
    if row.get('excluded_resolution'):
        packet['focus']['excluded_resolution'] = True
    return packet


def reviewed_seed(path):
    """Only explicitly selected, reviewed text and SQL references are eligible."""
    if not path:
        return []
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or path.suffix.lower() != '.html':
        raise ValueError('Choose the absolute path of a reviewed static HTML reference index.')
    cards = kb.load_index(path)
    for card in cards:
        if (card.get('origin') or 'suggestions' in card or card.get('part') != 'file'
                or Path(card['source']).suffix.lower() not in ('.txt', '.md', '.sql')):
            raise ValueError('Only a reviewed static index built from text, Markdown or SQL is supported.')
    return cards


def seed_rows(cards):
    for c in cards:
        if c['kind'] != 'note' or c['basis'] == 'candidate' or not c['date']:
            continue
        yield dict(id='seed:' + c['id'], source=c['source'], title=c['title'], text=c['summary'],
                   when=c['date'], status='reference', tickets=c['tickets'])


def compile_view(packets, seed):
    """Rebuild all links and rankings from the currently visible issues."""
    routing.decorate(packets)
    ordered = sorted(packets, key=lambda p: (p['record']['updated'], p['record']['id']), reverse=True)
    cards = [c.copy() for c in seed]
    archive = list(seed_rows(seed))
    lookup = {r['id']: r['id'][5:] for r in archive}
    focus = []
    for item in ordered:
        row = item['record']
        if row['id'] in lookup:
            raise ValueError('Duplicate issue in snapshot.')
        main = item['focus'].copy()
        lookup[row['id']] = main['id']
        focus.append((main, row))
        cards.append(main)
        cards.extend(c.copy() for c in item['evidence'])
        # The latest resolution must predate the new case.
        if row['status'] == 'resolved' and not main.get('excluded_resolution'):
            archive.append(dict(row, when=row['updated']))
    index = similarity.prepare(archive)
    anchored = kb.arrange(cards)
    anchors = {c['id']: c for c in anchored}
    priority = []
    for main, row in focus:
        if row['status'] == 'open':
            priority.append(main['id'])
            anchors[main['id']]['suggestions'] = [
                dict(card=lookup[h['id']], matched=h['matched'], differences=h['differences'],
                     status=h['status']) for h in similarity.similar(row, index)]
    order = dict.fromkeys(priority + [main['id'] for main, _ in focus] + list(anchors))
    return [anchors[i] for i in order]


def stamp(now):
    return now.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def sync(cfg, home, jira_get, now=None, file_key=None):
    """Refresh a scoped snapshot, stage wiki drafts and checkpoint opaque IDs."""
    home = Path(home)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = home / DATABASE
    if database.is_symlink() or (home / 'relay.sqlite3').exists():
        raise ValueError('Choose a new restricted Jira-only state directory.')
    scope = {key: cfg.get(key) for key in ['profile', 'jira', 'reviewed_seed']}
    sig = sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    with closing(sqlite3.connect(database, timeout=1)) as db, db:
        db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS checkpoint (id INTEGER PRIMARY KEY, profile TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY, digest TEXT, matches TEXT)')
        saved = db.execute('SELECT profile FROM checkpoint WHERE id=1').fetchone()
        if saved and saved[0] != sig:
            raise ValueError('Source settings or identity changed. Use a fresh restricted state directory.')
        seed = reviewed_seed(cfg.get('reviewed_seed'))
        if file_key and not cfg['jira'].get('include_attachments'):
            raise ValueError('Attachment reading is disabled in this profile.')
        # Complete pagination first. The agent and browser cannot supply download URLs.
        rows=list(jira_read.snapshot(cfg['jira'],jira_get))
        target=home/'CaseRelay.html'
        earlier,log=[],[]
        if target.is_file() and not target.is_symlink():
            earlier,log=kb.load_index(target),kb.load_changes(target)
        file_stats={}
        if cfg['jira'].get('include_attachments'):
            file_stats=attachments.materialize(rows,jira_get,earlier,file_key)
        packets=[summarize(r,track_evidence=True) for r in rows]
        before = {key: (digest, json.loads(matches)) for key, digest, matches in
                  db.execute('SELECT id,digest,matches FROM seen')}
        current = {}
        view = compile_view(packets, seed)
        visible = {c['id'] for c in view}
        matches = {}
        by_id = {c['id']: c for c in view}
        for p in packets:
            key = sha256(p['record']['id'].encode()).hexdigest()
            current[key] = sha256(json.dumps(p, sort_keys=True).encode()).hexdigest()
            main = by_id[p['focus']['id']]
            matches[key] = [h['card'] for h in main.get('suggestions', [])]
            if 'suggestions' in main and key in before and before[key][0] != current[key]:
                # Never retain text, old match explanations or withdrawn references.
                previous = [dict(card=cid) for cid in before[key][1] if cid in visible]
                if previous:
                    main['previous'] = {'suggestions': previous}
        stats = dict(as_of=stamp(now or datetime.now(timezone.utc)), jira=len(packets),
                     new=len(current.keys()-before.keys()), removed=len(before.keys()-current.keys()),
                     revised=sum(current[k] != before[k][0] for k in current.keys() & before.keys()),
                     suggested=sum(bool(c.get('suggestions')) for c in view), cards=len(view))
        stats.update(file_stats)
        daily_history.checkpoint(db, rows, stats['as_of'], cfg.get('daily_history', False))
        db.execute('DELETE FROM seen')
        db.executemany('INSERT INTO seen VALUES (?,?,?)',
                       [(k, digest, json.dumps(matches[k])) for k, digest in current.items()])
        db.execute('INSERT OR REPLACE INTO checkpoint VALUES(1,?)', (sig,))
        # The daily log names only records that are still visible. Removed issues are counted.
        moment = now or datetime.now(timezone.utc)
        log = kb.track(earlier, log, view, moment.astimezone().date().isoformat(), stamp(moment), 'sync')
        # Coordinate the human review inbox with the same complete snapshot.
        learning.refresh(home, view, stats, lambda: kb.write_index(
            view, target, True, relay=stats, changes=log))
    return stats
