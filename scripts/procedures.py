"""Profile-wide checks with a separate, human-verified source and a review date.

These records have an independent retention basis. No Jira fields or citations
are copied automatically. Keep the operator's approved audience per profile.
"""
from datetime import datetime, timezone, date, timedelta
import json
import re
import unicodedata

import learning

FIELDS = {'title': 120, 'scope': 140, 'check': 900, 'exception': 400,
          'reference': 200, 'owner': 100, 'expires': 10}
ACTIONS = {'procedure_save', 'procedure_approve', 'procedure_apply',
           'procedure_retire', 'procedure_discard'}
CASE = re.compile(r'(?ai)(?<![\w-])[a-z][a-z0-9_]{0,31}-[1-9]\d*\b|[a-z]+://|www\.|@|\b\d{9,}\b')


def today():
    return datetime.now(timezone.utc).date()


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='procedures'").fetchone()


def visible(db, reviewer):
    if not exists(db):
        return []
    current = today().isoformat()
    items = []
    for uid, rev, raw in db.execute('SELECT id,rev,body FROM procedures ORDER BY rev DESC'):
        item = json.loads(raw)
        page = item.get('page')
        expired = bool(page and page['expires'] <= current)
        if reviewer:
            items.append(dict(item, id=uid, rev=rev, expired=expired))
        elif page and not expired:
            items.append(dict(id=uid, rev=page['version'], page=page))
    return items


def fields(p):
    data = {key: learning.clean(p.get(key), cap) for key, cap in FIELDS.items()}
    for key, value in data.items():
        if key != 'expires' and CASE.search(unicodedata.normalize('NFKC', value)):
            raise ValueError('Use a general procedure. Remove ticket IDs, personal details and URLs.')
    if len(data['reference']) < 6 or len(data['check']) < 8 or p.get('independent') is not True:
        raise ValueError('Confirm a separate source and supply a reusable verification step.')
    stop = date.fromisoformat(data['expires'])
    if stop.isoformat() != data['expires'] or not today() < stop <= today() + timedelta(days=366):
        raise ValueError('Choose a UTC review date in the next 366 days.')
    return data


def change(home, actor, reviewer, action, p):
    if not reviewer or action not in ACTIONS:
        raise ValueError('A registered reviewer must decide on procedures.')
    uid, expected = p.get('id', 0), p.get('rev', 0)
    if type(uid) is not int or type(expected) is not int or min(uid, expected) < 0:
        raise ValueError('Choose a current procedure.')
    with learning.transaction(home, True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS procedures(id INTEGER PRIMARY KEY AUTOINCREMENT, rev INTEGER, body TEXT)')
        row = db.execute('SELECT rev,body FROM procedures WHERE id=?', (uid,)).fetchone()
        if uid and (not row or row[0] != expected):
            raise ValueError('This procedure changed. Refresh before deciding.')
        if not uid and (expected or action != 'procedure_save'):
            raise ValueError('Select an existing procedure.')
        item = json.loads(row[1]) if row else {}
        rev = learning.next_revision(db)
        reason = learning.clean(p.get('reason'), 240)
        if CASE.search(unicodedata.normalize('NFKC', reason)):
            raise ValueError('Omit ticket identifiers, links and personal information from the reason.')
        if action == 'procedure_save':
            data = fields(p)
            if not uid:
                uid = db.execute("INSERT INTO procedures(rev,body) VALUES(0,'{}')").lastrowid
            item['draft'] = data
            item.pop('approval', None)
        elif p.get('confirmed') is not True:
            raise ValueError('Confirm the exact decision.')
        elif action == 'procedure_retire':
            if not item.get('page'):
                raise ValueError('There is no published procedure.')
            item.clear()
        elif not item.get('draft'):
            raise ValueError('Create a draft first.')
        elif action == 'procedure_discard':
            item.pop('draft')
            item.pop('approval', None)
        elif item['draft']['expires'] <= today().isoformat():
            raise ValueError('The review date passed. Revalidate this procedure.')
        elif action == 'procedure_approve':
            if item.get('approval'):
                raise ValueError('This revision is already approved.')
            item['approval'] = dict(by=actor, at=learning.stamp(), rev=rev)
        else:
            if item.get('approval', {}).get('rev') != expected:
                raise ValueError('A separate approval is required before publication.')
            item['page'] = dict(item.pop('draft'), version=rev)
            item.pop('approval')
        if item:
            db.execute('UPDATE procedures SET rev=?,body=? WHERE id=?', (rev, learning.dump(item), uid))
        else:
            db.execute('DELETE FROM procedures WHERE id=?', (uid,))
        learning.event(db, actor, '', action.replace('_', ' '), f'P{uid} · {reason}', rev)
