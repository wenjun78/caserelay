"""Local analyst feedback. No path from a submission to an approval or Jira write."""
import json
import re

CATEGORIES = ('answer', 'article', 'bug', 'idea')
STATES = ('new', 'planned', 'done', 'declined')


def checklist(category, text, lang='en'):
    """A conservative fallback. Keep this distinct from model-generated suggestions."""
    checks = {
        'answer': ('Repeat the question with the cited evidence. Check the scope and add a test for the expected answer.',
                   '用引用的依据重新提问，核对适用范围，并补充一项预期回答测试。'),
        'article': ('Compare the disputed wording with the resolution. Add the missing condition and test a case where it does not apply.',
                    '核对有争议的原文和解决记录，补充适用条件，并用不适用的反例复核。'),
        'bug': ('Reproduce the reported behavior with a fictional case. Record expected and actual results, then verify the fix against both.',
                '用模拟工单复现，记录预期结果与实际结果，修复后再次验证。'),
        'idea': ('Describe who needs this change and the task it should simplify. Try one example and verify the existing workflow still works.',
                 '确认使用者与需要简化的步骤，用一个实例试验，并核对原有流程是否正常。')
    }
    if re.search(r'(?i)citations?|sources?|links?|引用|来源|链接', text):
        pair = ('Open the cited version and its source ticket. Verify the excerpt and check how a withdrawn source is handled.',
                '打开引用的版本与原工单，核对摘录，并检查来源移除后的处理。')
    elif re.search(r'(?i)assign|routing|handler|指派|分配|经办人', text):
        pair = ('Compare the suggested handler with the cited cases and timings. Check whether the team roster has changed. Keep assignment manual in Jira.',
                '根据引用工单及用时核对推荐经办人，确认值班名单是否变化。仍由人工在 Jira 指派。')
    else:
        pair = checks[category]
    return pair[lang == 'zh']


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_feedback'").fetchone()


def _identity(page):
    """New feedback on a pre-upgrade article can still bind to an exact edition."""
    import learning as register
    return page.get('edition_id') or 'legacy-' + register.signature(page)


def visible(db, actor, reviewer):
    if not exists(db):
        return []
    query = 'SELECT body FROM user_feedback'
    args = ()
    if not reviewer:
        query += ' WHERE owner=?'
        args = (actor,)
    items = []
    active = {}
    for (raw,) in db.execute(query + ' ORDER BY id DESC', args):
        item = json.loads(raw)
        if item.get('version'):
            # Never infer an earlier citation's identity from recycled display
            # numbers. Old reports without an edition ID remain readable only.
            key = item['key']
            if key not in active:
                record = db.execute('SELECT body FROM cases WHERE key=?', (key,)).fetchone()
                row = json.loads(record[0]) if record else {}
                active[key] = row.get('page') if not row.get('suspended') else None
            page = active[key]
            if (not page or page['version'] != item['version']
                    or _identity(page) != item.get('edition_id')):
                item['archived_version'] = item.pop('version')
        item.pop('edition_id', None)
        if not reviewer:
            for field in ('suggestion','engine','refs','actor'):
                item.pop(field, None)
        items.append(item)
    return items


def prune(db, keys):
    if not exists(db):
        return
    for idx, raw in db.execute('SELECT id,body FROM user_feedback').fetchall():
        if set(json.loads(raw)['refs']) - keys:
            db.execute('DELETE FROM user_feedback WHERE id=?', (idx,))


def change(db, actor, action, payload, tickets, snapshot, suggestion):
    import learning as register
    db.execute('CREATE TABLE IF NOT EXISTS user_feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, body TEXT)')
    if action == 'submit_item':
        key = payload.get('key', '')
        category = payload.get('category')
        if category not in CATEGORIES or (key and key not in tickets) or not isinstance(key, str):
            raise ValueError('Choose a category and a visible ticket or general feedback.')
        if payload.get('as_of', snapshot) != snapshot:
            raise ValueError('Refresh and check the source before submitting.')
        text = register.clean(payload.get('text'), 1500)
        if payload.get('version') is not None:
            page = register.records(db).get(key, {})
            if (type(payload['version']) != int or page.get('suspended') or
                    (page.get('page') or {}).get('version') != payload['version']):
                raise ValueError('The cited wiki page changed. Read the latest version first.')
        message = checklist(category, text, payload.get('lang'))
        engine = 'checklist'
        if suggestion:
            try:
                message = register.clean(suggestion.get('text'), 2400)
                engine = 'model'
            except ValueError:
                pass
        idx = db.execute('INSERT INTO user_feedback(owner) VALUES(?)',(actor,)).lastrowid
        row = dict(id=idx, key=key, text=text, actor=actor, category=category, status='new',
                   version=payload.get('version'), created=register.stamp(), replies=[],
                   suggestion=message, engine=engine, refs=[key] if key else [])
        if row['version']:
            row['edition_id'] = _identity(page['page'])
        event = 'feedback received'
    else:
        idx = payload.get('id')
        result = db.execute('SELECT body FROM user_feedback WHERE id=?',(idx,)).fetchone() if type(idx)==int else None
        if not result:
            raise ValueError('This feedback is no longer available.')
        row = json.loads(result[0])
        if type(payload.get('rev')) != int or payload['rev'] != row['rev']:
            raise ValueError('Refresh to read the latest feedback decision.')
        status = payload.get('status')
        if status not in STATES:
            raise ValueError('Choose a feedback status.')
        reply = register.clean(payload.get('reason'), 750)
        row['status'] = status
        row['replies'].append(dict(text=reply, at=register.stamp(), status=status))
        event = 'feedback ' + status
    row['rev'] = register.next_revision(db)
    refs = set(row['refs'])
    for part in [row['text'], row['suggestion']] + [r['text'] for r in row['replies']]:
        refs |= register.mentioned_keys(row['key'], part, tickets) & tickets.keys()
    row['refs'] = sorted(refs)
    db.execute('UPDATE user_feedback SET body=? WHERE id=?',(register.dump(row),idx))
    # The shared review log never holds the body or private reply.
    register.event(db, actor, row['key'], event, 'F-'+str(idx), row['rev'])
    return idx
