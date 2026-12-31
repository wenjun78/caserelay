"""Human decisions for a versioned local Markdown page. No remote writes."""
import argparse
from contextlib import closing
from datetime import date, datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

import editor
import knowledge as kb


def account():
    """Identify the active local account independently of the submitted note."""
    if os.name == 'nt':
        import ctypes
        n = ctypes.c_ulong(257)
        buf = ctypes.create_unicode_buffer(n.value)
        if not ctypes.windll.advapi32.GetUserNameW(buf, ctypes.byref(n)):
            raise ValueError('Could not read the Windows account.')
        return buf.value
    import pwd
    return pwd.getpwuid(os.geteuid()).pw_name


def fingerprint(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def file_signature(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError('Input is no longer a regular file.')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def log(db, number, event, reason='', version=None):
    db.execute('INSERT INTO events VALUES(?,?,?,?,?,?)',
               (now(), number, event, account(), reason, version))


def init(path, index, wiki, roots, reviewers):
    """Start a new register from an existing, already approved page."""
    if path.suffix.lower() not in ('.sqlite', '.db'):
        raise ValueError('Choose a new .sqlite or .db file in a restricted local folder.')
    kb.load_index(index)
    base = kb.read_text_source(wiki, ('.md', '.txt'))
    if any(not r.is_dir() for r in roots) or not base.strip():
        raise ValueError('Provide a nonempty baseline and existing source folders.')
    cfg = dict(index=str(index.absolute()), wiki=str(wiki.absolute()), seed=fingerprint(base),
               roots=[str(r.resolve()) for r in roots], reviewers=reviewers or [account()])
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), 'wb'):
        pass
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE config(data TEXT NOT NULL);
            CREATE TABLE pages(version INTEGER PRIMARY KEY, proposal INTEGER UNIQUE, body TEXT NOT NULL);
            CREATE TABLE requests(id INTEGER PRIMARY KEY, state TEXT NOT NULL, base INTEGER NOT NULL,
                parent INTEGER, draft TEXT NOT NULL, target INTEGER, digest TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE events(at TEXT, proposal INTEGER, event TEXT, actor TEXT, reason TEXT, version INTEGER);
        """)
        db.execute('INSERT INTO config VALUES(?)', (encode(cfg),))
        db.execute('INSERT INTO pages VALUES(0,NULL,?)', (base,))
        log(db, None, 'baseline', version=0)
    return dict(version=0, reviewers=cfg['reviewers'], scope='local copy only')


def connect(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Select an existing review register.')
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=rw', uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def config(db):
    return json.loads(db.execute('SELECT data FROM config').fetchone()[0])


def page(db, version=None):
    row = db.execute('SELECT * FROM pages ORDER BY version DESC LIMIT 1' if version is None
                     else 'SELECT * FROM pages WHERE version=?',
                     () if version is None else (version,)).fetchone()
    if row is None:
        raise ValueError('Unknown page version.')
    return dict(row)


def request(db, number):
    row = db.execute('SELECT * FROM requests WHERE id=?', (number,)).fetchone()
    if row is None:
        raise ValueError('Unknown proposal.')
    return dict(row)


def history(db, day=None):
    if day is not None:
        day = date.fromisoformat(day).isoformat()
    rows = db.execute('SELECT * FROM events WHERE ? IS NULL OR substr(at,1,10)=? ORDER BY rowid',
                      (day, day))
    return [dict(r) for r in rows]


def preview_lines(before, patch):
    """Apply only this process's generated hunks to memory, checking every context line."""
    if patch['withheld_context']:
        raise ValueError('Use a redacted page so every proposed change is visible.')
    lines = before.splitlines()
    out = []
    pos = 0
    for row in patch['diff'].splitlines()[2:]:
        if row.startswith('@@ '):
            match = re.fullmatch(r'@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@', row)
            if not match or int(match[1])-1 < pos:
                raise ValueError('Patch does not match the page.')
            start = int(match[1])-1
            out.extend(lines[pos:start])
            pos = start
        elif row.startswith('+'):
            out.append(row[1:])
        elif row.startswith((' ', '-')) and pos < len(lines) and row[1:] == lines[pos]:
            if row.startswith(' '):
                out.append(lines[pos])
            pos += 1
        else:
            raise ValueError('Patch context changed.')
    return out + lines[pos:]


def clean_line(text):
    return re.sub(r'\s+\[[^][]+\]$', '', re.sub(r'^[-*•]\s+', '', text.strip())).casefold()


def proposed_page(body, report, target, note):
    """Support additions and narrowly targeted amendments of a single resolution."""
    old = body.splitlines()
    edit = report['edit']
    proposed = preview_lines(body, edit['patch'])
    seen = {clean_line(line) for line in old}
    if target is not None:
        replaceable = re.compile(r'(?i)^(resolution|workaround|fix|处理方法|修复)\s*[:：]')
        choices = [s for s in edit['insert'] if replaceable.match(s)]
        if not (1 <= target <= len(old) and len(choices) == 1
                and replaceable.match(clean_line(old[target-1]))):
            raise ValueError('Specify an existing resolution line and exactly one new resolution.')
        if clean_line(choices[0]) in seen:
            raise ValueError('Resolution already present.')
        # This mode replaces only the requested line. Do not silently accept other changes.
        if any(not re.match(r'(?i)^(scope|verification|next check|范围|验证)\s*[:：]', s)
               for s in edit['insert'] if s != choices[0] and clean_line(s) not in seen):
            raise ValueError('Submit other new findings separately from a line replacement.')
        prefix = re.match(r'^\s*(?:[-*•]\s+)?', old[target-1])[0]
        header = next((s for s in reversed(old[:target-1]) if s.startswith('#')), '')
        def scope(s):
            return editor._scope(re.sub(r'(?i)\bCanada\b|加拿大','CA',s))
        if editor._apart(scope(note),scope(header+' '+old[target-1])):
            raise ValueError('The proposed scope differs from the target section or line.')
        # Show scope and verification alongside the replacement, even if a fact is
        # known elsewhere in the evidence index. Avoid redundant insertions.
        fields = [s.strip() for s in note.splitlines() if re.match(
            r'(?i)^(scope|verification|next check|范围|验证)\s*[:：]',s.strip())]
        citation = re.search(r'\s+\[[^][]+\]$',choices[0])
        stamp = citation[0] if citation else ''
        near = {clean_line(x) for x in old[max(0,target-2):target+1]}
        extra = [prefix+s+stamp for s in fields if clean_line(s) not in near]
        proposed = old[:target-1] + [prefix + choices[0]] + extra + old[target:]
    else:
        # Replaying a previously accepted note must not duplicate a rule.
        existing = set(old)
        proposed = [s for s in proposed if s in existing or clean_line(s) not in seen]
    return '\n'.join(proposed) + ('\n' if body.endswith('\n') else '')


def approved_cards(current):
    """Keep approved answers separate and traceable to an exact local revision."""
    subject = ''
    result = []
    for lineno, raw in enumerate(current['body'].splitlines(), 1):
        if raw.startswith('#'):
            subject = raw.lstrip('# ').strip()
        entry = re.sub(r'^[-*•]\s+', '', raw.strip())
        item = re.sub(r'\s+\[(?:[A-Z0-9-]+, )*\d{4}-\d{2}-\d{2}\]$', '',entry)
        attr = kb.ATTR.fullmatch(item)
        if kb.SKIP.search(entry):
            continue
        when = re.search(r'(\d{4}-\d{2}-\d{2})\]$',entry)
        if not attr:
            for e in kb.contacts(item):
                result.append(kb.card('contact',e['name']+' · '+e['role'],item,
                                      f"Approved v{current['version']}",'approved page',lineno,
                                      when[1] if when else '',e['system'],e['scope'],kb.uniq(kb.CASE.findall(entry)),
                                      name=e['name'],role=e['role'],basis=e['basis'],path=subject))
            continue
        result.append(kb.card('note',subject+' · '+attr[1],attr[2],
                              f"Approved v{current['version']}",'approved page',lineno,
                              when[1] if when else '',tickets=kb.uniq(kb.CASE.findall(entry)),
                              basis='reviewed',path=subject))
    return kb.arrange(result)


def source_proof(cards, report, roots, draft):
    """Resolve supporting cards, bind local evidence to this exact proposal."""
    references = {x['record'] for x in report['related']}
    for bucket in ('counterexamples', 'safeguards', 'contradictions', 'duplicates', 'other_causes'):
        for hit in report.get(bucket, []):
            if hit.get('existing'):
                references.add(hit['existing']['record'])
    cited = {k.upper() for k in kb.CASE.findall(draft)}
    proof, hashes = [], {}
    for card in cards:
        if card['id'] not in references and not (
                cited.intersection(card['tickets']) and card['kind']=='note'):
            continue
        ref = dict(source=card['source'], line=card['line'], date=card['date'],
                   record=card['id'], text=card['summary'])
        if card['part'] == 'approved page':
            ref['status'] = 'approved local version'
        elif card['part'] != 'file':
            ref['status'] = 'check in Jira'
        elif not roots:
            ref['status'] = 'manual check required'
        else:
            matches = []
            for folder in roots:
                root = Path(folder)
                f = root / card['source']
                if root in f.resolve().parents and f.is_file() and not f.is_symlink():
                    matches.append((root, f))
            if len(matches) != 1:
                raise ValueError('A cited source is missing or ambiguous. Rebuild the evidence index.')
            root, f = matches[0]
            if f not in hashes:
                hashes[f] = file_signature(f)
            ref['file_digest'] = hashes[f]
            ref['status'] = kb._original(card, root, 0)['status']
            if ref['status'] in ('differs','unavailable','changed') and (card['basis']=='reported' or card['kind']=='contact'):
                raise ValueError('Source wording differs. Check the original and rebuild the evidence index.')
        proof.append(ref)
    return proof


def prepare(db, draft, target=None):
    cfg = config(db)
    index, wiki = Path(cfg['index']), Path(cfg['wiki'])
    current = page(db)
    if fingerprint(kb.read_text_source(wiki, ('.txt','.md'))) != cfg['seed']:
        raise ValueError('The external baseline changed. Reconcile with the approved page first.')
    signature = file_signature(index)
    cards = kb.load_index(index)
    note = kb.read_text_source(draft, ('.md','.txt'))
    # Compare with the approved rules on this page, including changes made since the last import.
    known = {c['summary'].casefold() for c in cards}
    cards += [c for c in approved_cards(current) if c['line'] != target and c['summary'].casefold() not in known]
    report = editor.review(cards, note, draft.name, current['body'], wiki.name)
    proof = source_proof(cards, report, cfg['roots'], note)
    if signature != file_signature(index):
        raise ValueError('Index refreshed. Retry on a stable version.')
    if report['withheld_lines'] or kb.SKIP.search(note):
        raise ValueError('Remove sensitive material and resubmit the redacted draft.')
    status = report['verdict']
    missing_keys = sorted({k.upper() for k in kb.CASE.findall(note)} -
                          {k.upper() for c in cards if c['part']!='approved page' for k in c['tickets']})
    if missing_keys:
        report['missing'].append(dict(what='unverified citations',
            why='No evidence in this index for '+', '.join(missing_keys)+'. Supply the original records.'))
        if status in ('merge', 'add'):
            status='revise'
    if report.get('on_record_conflicts'):
        status = 'hold'
    if status in ('merge','add') and report['edit'].get('patch'):
        updated = proposed_page(current['body'], report, target, note)
        status = 'pending' if updated != current['body'] else 'duplicate'
    else:
        updated = current['body']
        if status not in ('hold','revise','duplicate'):
            status = 'revise'
    patch = '\n'.join(difflib.unified_diff(current['body'].splitlines(), updated.splitlines(),
                                          'approved.md', 'proposed.md', lineterm=''))
    if kb.SKIP.search(patch):
        raise ValueError('Remove sensitive patch context in the approved baseline first.')
    if status == 'pending' and not patch:
        raise ValueError('No visible change.')
    result = dict(assessment=status, base=current['version'], evidence=proof, diff=patch,
                  section=report['edit']['section'], draft=note, target=target,
                  findings={k:report.get(k,[]) for k in ('contradictions','duplicates',
                            'counterexamples','safeguards','missing','other_causes','scope_differences','on_record_conflicts')})
    binding = dict(review=result, index=signature, base=fingerprint(current['body']),
                   proposed=fingerprint(updated), reviewers=cfg['reviewers'])
    return result, updated, fingerprint(encode(binding))


def submit(db, draft, parent=None, target=None):
    with db:
        db.execute('BEGIN IMMEDIATE')
        report, _, digest = prepare(db, draft, target)
        if parent is not None:
            old = request(db, parent)
            if old['state'] in ('applied', 'superseded', 'rejected'):
                raise ValueError('Only an open, returned or stale proposal can be revised.')
            db.execute("UPDATE requests SET state='superseded' WHERE id=?", (parent,))
            log(db, parent, 'superseded')
        row = db.execute('INSERT INTO requests VALUES(NULL,?,?,?,?,?,?,?)',
                         (report['assessment'], report['base'], parent, str(draft.absolute()), target, digest, now()))
        number = row.lastrowid
        log(db, number, report['assessment'], version=report['base'])
    return dict(id=number, state=report['assessment'], revises=parent, **report)


def snapshot(db, row):
    if page(db)['version'] != row['base']:
        return None, 'Another change reached the approved page first.'
    try:
        report, after, digest = prepare(db, Path(row['draft']), row['target'])
    except (ValueError, OSError, KeyError, TypeError, IndexError):
        return None, 'Draft, baseline or supporting evidence is missing or changed.'
    if row['digest'] != digest:
        return None, 'Draft, evidence or proposed change has changed.'
    return report, after


def queue(db):
    entries = [dict(r) for r in db.execute('SELECT id,state,base,parent,created FROM requests ORDER BY id DESC')]
    for row in entries:
        if row['state'] in ('approved', 'pending'):
            row['state'] = inspect(db, row['id'])['state']
    return entries


def inspect(db, number):
    row = request(db, number)
    result = {k:v for k,v in row.items() if k!='draft'}
    if row['state'] in ('applied','rejected','superseded','stale','returned'):
        result['history'] = [e for e in history(db) if e['proposal']==number]
        if row['state']=='applied':
            before, after = page(db,row['base']),page(db,row['base']+1)
            result['diff'] = '\n'.join(difflib.unified_diff(before['body'].splitlines(),
                                      after['body'].splitlines(), 'before.md','after.md',lineterm=''))
        return result
    report, detail = snapshot(db,row)
    if not report:
        result.update(state='stale',reason=detail)
    else:
        result.update(report)
    return result


def prompt(action, number, report):
    """Human-only CLI boundary. There is deliberately no unattended approval flag."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError('A reviewer must run this command in an interactive terminal.')
    print(f"Proposal {number}, {report['state']}, page v{report['base']}, {report['digest'][:12]}")
    print(safe_display(report['draft']))
    for e in report['evidence']:
        print(safe_display(f"{e['source']}:{e['line']}  {e['date']}  [{e['status']}]  {e['text']}"))
    for kind, entries in report['findings'].items():
        if entries and kind not in ('duplicates','safeguards'):
            print(safe_display(kind+' '+json.dumps(entries, ensure_ascii=False)))
    print('\nProposed change to the local page only\n' + safe_display(report.get('diff','')))
    print('Review the full diff and the cited sources. Check any manual evidence independently.')
    reason = input('Reason for this decision (no personal data): ').strip()
    if not reason or len(reason)>300 or kb.SKIP.search(reason):
        raise ValueError('A short, non-sensitive reason is required.')
    token = f'{action.upper()} {number}'
    if input(f'Type {token} to confirm, or press Enter to cancel: ').strip() != token:
        raise ValueError('Decision cancelled.')
    return reason


def safe_display(text):
    return ''.join(c if c in '\n\t' or unicodedata.category(c) not in ('Cc','Cf') else repr(c)
                   for c in text)


def decide(db, number, action):
    """No page mutation on approval. Re-read everything after the human prompt."""
    permitted = {'approve':('pending',), 'apply':('approved',),
                 'return':('pending','approved','hold','revise'),
                 'reject':('pending','approved','hold','revise')}
    states = dict(approve='approved',apply='applied',reject='rejected', **{'return':'returned'})
    if account() not in config(db)['reviewers']:
        raise ValueError('The active OS account is not on this register’s reviewer list.')
    row = request(db,number)
    if action not in permitted or row['state'] not in permitted[action]:
        raise ValueError('This action is not allowed in state '+row['state']+'.')
    shown = inspect(db,number)
    reason = None if shown['state']=='stale' else prompt(action,number,shown)
    with db:
        db.execute('BEGIN IMMEDIATE')
        if row != request(db,number) or account() not in config(db)['reviewers']:
            raise ValueError('Decision changed during review. Read the current proposal again.')
        report, after = snapshot(db,row)
        version = row['base']
        if reason is None or not report:
            state,reason = 'stale','Inputs changed. Submit a fresh review.'
        else:
            state = states[action]
            if action=='apply':
                version += 1
                db.execute('INSERT INTO pages VALUES(?,?,?)',(version,number,after))
        db.execute('UPDATE requests SET state=? WHERE id=?',(state,number))
        log(db, number, state, reason, version)
        if state == 'applied':
            for other in db.execute("SELECT id FROM requests WHERE state IN ('pending','approved') AND base<?",
                                    (version,)).fetchall():
                db.execute("UPDATE requests SET state='stale' WHERE id=?", (other['id'],))
                log(db, other['id'], 'stale','Approved page changed.',version)
    return dict(id=number,state=state,version=version,reason=reason)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    cmds = ap.add_subparsers(dest='cmd', required=True)
    for name in ('init','submit','queue','search','show','approve','apply','return','reject','history','page'):
        cmd=cmds.add_parser(name)
        cmd.add_argument('register', type=Path)
        if name=='init':
            cmd.add_argument('index',type=Path)
            cmd.add_argument('wiki',type=Path)
            cmd.add_argument('--root',type=Path,action='append', default=[])
            cmd.add_argument('--reviewer',action='append', help='Allowed OS account, repeatable. Defaults to current account.')
        elif name=='submit':
            cmd.add_argument('draft',type=Path)
            cmd.add_argument('--revises',type=int)
            cmd.add_argument('--replace-line',type=int,help='Replace exactly one numbered resolution in the current page.')
        elif name in ('show','approve','apply','return','reject'):
            cmd.add_argument('id',type=int)
        elif name=='search':
            cmd.add_argument('question')
        elif name=='history':
            cmd.add_argument('--day')
        elif name=='page':
            cmd.add_argument('--version',type=int)
            cmd.add_argument('--export',type=Path,help='Save an approved snapshot as a NEW Markdown file.')
    a=ap.parse_args()
    try:
        if a.cmd=='init':
            result=init(a.register,a.index,a.wiki,a.root,a.reviewer)
        else:
            with closing(connect(a.register)) as db:
                if a.cmd=='submit':
                    result=submit(db,a.draft,a.revises,a.replace_line)
                elif a.cmd=='show':
                    result=inspect(db,a.id)
                elif a.cmd=='queue':
                    result=queue(db)
                elif a.cmd=='search':
                    result=kb.search(approved_cards(page(db)),a.question)
                elif a.cmd=='history':
                    result=history(db,a.day)
                elif a.cmd=='page':
                    result=page(db,a.version)
                    if a.export:
                        if a.export.suffix.lower()!='.md':
                            raise ValueError('Choose a new Markdown file.')
                        with os.fdopen(os.open(a.export,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w',encoding='utf-8') as f:
                            f.write(result['body'])
                else:
                    result=decide(db,a.id,a.cmd)
        print(safe_display(json.dumps(result,ensure_ascii=False,indent=2)))
    except (EOFError, ValueError, OSError, sqlite3.Error, KeyError, TypeError, IndexError) as exc:
        ap.error(str(exc))


if __name__=='__main__':
    main()
