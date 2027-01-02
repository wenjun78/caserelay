"""Cross-source lookup. Only explicit local searches can return file and SQL excerpts."""
import re
import knowledge as kb
import editor
import pricers
import learning
import assistant_model

TECH = re.compile(r'(?i)\b(?:sql|table[s]?|schema|database|queries|query|column|join)\b|数据库|表名|查询语句')
CONTACT = re.compile(r'(?i)\b(?:owners?|contacts?|pricers?|focals?|responsible|poc|pricing lead)\b|定价人|负责人|对接人|联系人')
KEY = re.compile(r'\b[A-Z][A-Z0-9_]*-[1-9][0-9]*\b', re.I)
STOP = {'find','search','get','give','any','check','checks','show','what','procedure','please','which',
        'our','how','me','about','tell','does','should','can','my','has','why','where','when','for','was',
        'file','files','attachment','attachments','sources','past','cases','ticket','tickets','source'}


def procedure_matches(items, text, *, automatic=False):
    words = kb.alias(text) - STOP
    target = editor._scope(text) if automatic else {}
    hits = []
    for item in items:
        if not item.get('page') or item.get('expired'):
            continue
        p = item['page']
        if automatic:
            scope = editor._scope(p['scope'])
            required = kb.alias(p['scope'])
            if not required or not required.issubset(kb.alias(text)):
                continue
            if any(v and (not target[k] or not target[k].issubset(v)) for k, v in scope.items()):
                continue
            if len(words & (kb.alias(p['title']) - required - STOP)) < 2:
                continue
        terms = kb.alias(' '.join(p[n] for n in ('scope','title','check','reference','owner')))
        score = len(words & terms)
        if score or re.search(r'(?i)\bP'+str(item['id'])+r'\b',text):
            hits.append((score, item))
    return [p for _,p in sorted(hits, key=lambda x:-x[0])[:3]]


def search(state, view, question, lang):
    """No unpublished drafts, review threads, directory-wide model prompts or raw files."""
    q = learning.clean(question, 1500)
    zh = lang == 'zh'
    hits, seen = [], set()
    def add(kind, label, snippet, **fields):
        unique = (kind, label)
        if unique not in seen:
            seen.add(unique)
            hits.append(dict(kind=kind, label=label, snippet=snippet if kind=='procedure' else snippet[:650], **fields))

    rows = {t['key']: t for t in state['tickets']}
    tech, who = TECH.search(q), CONTACT.search(q)
    projects = {k.partition('-')[0] for k in rows}
    ids = {k for k in KEY.findall(q.upper()) if k.partition('-')[0] in projects}
    requested = {pricers._market(w) for w in pricers._TERM.findall(q)} - {''}
    file_terms = set(re.findall(r'(?i)\b[\w.-]+\.(?:eml|pdf|xlsx?|pptx?|docx?|csv|tsv|txt|md|json|log|png|jpe?g|gif|webp)\b',q.casefold()))
    words = kb.alias(q) - STOP
    if not tech and not who:
        for page in assistant_model.wiki_matches(state, q):
            add('wiki', page['key']+' v'+str(page['version']), page['text'],
                key=page['key'], version=page['version'])
        if not ids:
            for proc in procedure_matches(state.get('procedures', []), q):
                p = proc['page']
                add('procedure', f"P{proc['id']} · {p['title']}",
                    f"{p['scope']} — {p['check']} / {p['exception']}", id=proc['id'], version=p['version'])
        tickets, files = [], []
        for key, row in rows.items():
            if ids and key not in ids:
                continue
            parts = [row['title'],row['summary']] + [e['text'] for e in row.get('evidence', [])]
            match, part = max(((len(words & kb.alias(s)), s) for s in parts), key=lambda x:x[0])
            if not file_terms and (ids or match):
                tickets.append((match, key, part or row['title']))
            for f in row.get('attachments', []):
                filename = f['name']
                if file_terms and not any(term in filename.casefold() for term in file_terms):
                    continue
                for x in f.get('excerpts', []):
                    score = len(words & kb.alias(filename+' '+x['text']))
                    if score or ids:
                        files.append((score, key, filename, x['location'], x['text']))
        for _, key, name, loc, line in sorted(files, reverse=True)[:3]:
            add('file', f'{key} · {name} · {loc}', line, key=key)
        for _, key, snippet in sorted(tickets, reverse=True)[:4]:
            add('ticket', key, snippet, key=key)
    cards = [c for c in view if (c.get('part')=='file' or c['kind'] in ('query','contact') or c.get('tables'))
             and (not ids or ids.intersection(c.get('tickets', [])))]
    if tech:
        cards = [c for c in cards if c['kind']=='query' or c.get('tables') or c.get('db')]
    elif who:
        cards = [c for c in cards if c['kind']=='contact']
    lookup = re.sub(r'(?i)\bpricers\b','pricer', q)
    if tech:
        lookup = lookup.replace('查询语句',' SQL ') + ' SQL'
    if who and not tech:
        role = ('cost' if re.search(r'(?i)\bcosts?\b|成本', q) else
                'price' if re.search(r'(?i)\b(?:price|pricing|pricers?)\b|价格|定价|报价', q) else
                'system' if re.search(r'(?i)\bsystem\b|系统',q) else None)
        if role:
            cards = [c for c in cards if c.get('role') == role]
        if requested:
            cards = [c for c in cards if requested.intersection(
                pricers._market(w) for w in pricers._TERM.findall(c.get('scope','')))]
        for place in re.findall(r'\bin\s+([A-Za-z]+)', q):
            if not pricers._market(place) and not kb.SYS.fullmatch(place):
                cards = []
        lookup = re.sub(r'(?i)\bpricing\b', 'pricer', lookup)
        lookup = pricers._TERM.sub(lambda m: ' ' if pricers._market(m[0]) else m[0], lookup)
        lookup = re.sub('负责人|对接人|联系人|定价人|系统|请问|谁是|是谁',' ',lookup)+' contact'
    for c in kb.search(cards, lookup, 6):
        loc = c['source']+' · L'+str(c['line'])
        fields = dict(location=loc, date=c.get('date',''), basis=c.get('basis',''),
                      keys=[k for k in c.get('tickets',[]) if k in rows],
                      db=c.get('db',''), tables=c.get('tables',[]),
                      warning=c.get('warning',''), sql=c.get('sql','')[:4000])
        add(c['kind'], loc, c['summary'], **fields)
    if not hits:
        text = '没有匹配的可见记录。请尝试工单号、表名或关键词。' if zh else (
            'No matching visible records. Try a ticket key, table name or a shorter symptom.')
    elif tech:
        text = '找到历史技术依据。请在原文中核对，未执行查询。' if zh else (
            'Historical references. Check the database and tables at the source. No query was executed.')
    elif who:
        text = '请查看职责原文及日期，转介不代表当前负责人。' if zh else (
            'Check the role and date at the source. Referrals and past owners may be out of date.')
    else:
        text = '请先核对适用范围。工单与附件是排查线索。' if zh else (
            'Check the scope before applying guidance. Tickets and files are investigation leads.')
    if hits:
        text += '\n' + '\n'.join(r['label']+' — '+r['snippet'][:180] for r in hits[:3])
    state.update(answer=text, sources=[], results=hits, engine='local')
