"""Private, scoped case wiki. A completed Jira refresh can only propose content."""
from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

import editor
import attachments
import guide
import feedback_queue
import pricers
import replay
import tagging
import knowledge as kb

DB = 'wiki.sqlite3'
MAX_TEXT = 6000
ENGLISH = {'root cause':'Root cause','diagnosis':'Root cause','finding':'Finding',
           'resolution':'Resolution','fix':'Resolution','workaround':'Workaround',
           'verification':'Verification','next check':'Verification','scope':'Scope',
           'symptom':'Symptom','observation':'Symptom','exception':'Exception',
           'limitation':'Exception'}
LABELS = {**ENGLISH,'根因':'Root cause','结论':'Finding','处理方法':'Resolution',
          '修复':'Resolution','验证':'Verification','范围':'Scope','现象':'Symptom',
          '例外':'Exception','注意事项':'Exception'}
EXCLUDED = re.compile(r'(?i)\b(?:password|api[_-]?key|bearer|client[_-]?secret|jdbc:)\b|'
                      r'\S+@\S+|\b(?:select|delete|insert|update)\b.{1,150}\b(?:from|into|set)\b')
DECISIONS = {'approve','return','reject','apply','reopen'}


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def signature(obj):
    return hashlib.sha256(dump(obj).encode()).hexdigest()


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


@contextmanager
def transaction(home, change=False, initialize=False):
    path = Path(home)/DB
    if path.is_symlink() or not initialize and not path.is_file():
        raise ValueError('A successful complete sync is required before opening this workspace.')
    with closing(sqlite3.connect(path.resolve().as_uri()+('?mode=rwc' if initialize else
                                '?mode=rw' if change else '?mode=ro'),uri=True,timeout=8)) as db, db:
        if change:
            db.execute('PRAGMA secure_delete=ON')
        db.execute('BEGIN IMMEDIATE' if change else 'BEGIN')
        if initialize:
            db.execute('CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY, snapshot TEXT, as_of TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS cases (key TEXT PRIMARY KEY, body TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, at TEXT, actor TEXT, key TEXT, event TEXT, reason TEXT, rev INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS editions (key TEXT, version INTEGER, body TEXT, PRIMARY KEY (key,version))')
            db.execute('CREATE TABLE IF NOT EXISTS serial (id INTEGER PRIMARY KEY AUTOINCREMENT)')
        if change and not has_revisions(db):
            # A read-only session can open older profiles without migrating them.
            # The first successful write preserves the last known draft and each
            # published edition before changing anything, in the same transaction.
            db.execute('CREATE TABLE draft_revisions (key TEXT, rev INTEGER, body TEXT NOT NULL, PRIMARY KEY (key,rev))')
            for key,entry in legacy_revisions(db,records(db)):
                save_revision(db,key,entry)
        if change and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='publication_clock'").fetchone():
            # Older builds numbered each ticket separately and purged its editions
            # when access was withdrawn. The profile-wide review sequence survives
            # those purges and bounds every legacy publication number, even a lost one.
            high = db.execute("SELECT seq FROM sqlite_sequence WHERE name='serial'").fetchone()
            current = db.execute('SELECT COALESCE(MAX(version),0) FROM editions').fetchone()[0]
            db.execute('CREATE TABLE publication_clock (id INTEGER PRIMARY KEY CHECK(id=1), last INTEGER NOT NULL)')
            db.execute('INSERT INTO publication_clock VALUES(1,?)',(max(high[0] if high else 0,current),))
        yield db


def next_revision(db):
    # Never reuse a review ID when an issue is withdrawn, then becomes visible again.
    number = db.execute('INSERT INTO serial DEFAULT VALUES').lastrowid
    db.execute('DELETE FROM serial')
    return number


def next_publication(db):
    """Monotone across this profile without storing a withdrawn key or its digest."""
    db.execute('UPDATE publication_clock SET last=last+1 WHERE id=1')
    return db.execute('SELECT last FROM publication_clock WHERE id=1').fetchone()[0]


def event(db, who, key, verb, why, rev):
    db.execute('INSERT INTO events(at,actor,key,event,reason,rev) VALUES(?,?,?,?,?,?)',
               (stamp(),who,key,verb,why,rev))


def put(db,key,entry):
    db.execute('INSERT OR REPLACE INTO cases VALUES(?,?)',(key,dump(entry)))


def records(db):
    return {k:json.loads(body) for k,body in db.execute('SELECT key,body FROM cases ORDER BY key')}


def has_revisions(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft_revisions'").fetchone())


def legacy_revisions(db,rows):
    """Only surviving text is recoverable. Never invent an earlier edit or its author."""
    published={}
    for key,rev,actor,at in db.execute("SELECT key,rev,actor,at FROM events WHERE event='apply' ORDER BY id"):
        published.setdefault(key,[]).append((rev,actor,at))
    positions={}
    for key,version,body in db.execute('SELECT key,version,body FROM editions ORDER BY key,version'):
        log=published.get(key,[])
        position=positions.get(key,0)
        positions[key]=position+1
        if key in rows and position<len(log):
            rev,actor,at=log[position]
            yield key,dict(rev=rev,actor=actor,at=at,method='apply',version=version,
                           text=json.loads(body)['text'])
    for key,row in rows.items():
        d=row['draft']
        if d['status']!='applied' or not published.get(key):
            yield key,dict(rev=d['rev'],actor='',at='',method='legacy',text=d['text'])


def save_revision(db,key,entry):
    db.execute('INSERT INTO draft_revisions VALUES(?,?,?)',(key,entry['rev'],dump(entry)))


def snapshot_draft(db,d,actor,method,publication=None):
    # A review ID also advances for decisions, comments and rechecks. Only edits
    # and lifecycle boundaries should appear in the text comparison picker.
    entry=dict(rev=d['rev'],at=stamp(),actor=actor,method=method,text=d['text'])
    if method=='apply':
        entry.update(version=publication['version'],edition_id=publication['edition_id'])
    save_revision(db,d['key'],entry)


def review_drafts(db,rows):
    """Join snapshots for reviewers only. The bridge and analysts never receive them."""
    drafts={key:dict(row['draft'],revisions=[],suspended=bool(row.get('suspended')),
                     challenges=row.get('challenges',[])) for key,row in rows.items()}
    if has_revisions(db):
        stream=((k,json.loads(body)) for k,body in db.execute(
            'SELECT key,body FROM draft_revisions ORDER BY key,rev'))
    else:
        stream=legacy_revisions(db,rows)
    for key,entry in stream:
        if key in drafts:
            drafts[key]['revisions'].append(entry)
    return list(drafts.values())


def tickets_from(view, jira_base=None):
    """Keep only visible, minimized ticket evidence. Never expose raw API identities."""
    base = kb._jira_base(jira_base) if jira_base else None
    lookup = {c['id']:c['source'] for c in view if c.get('received')}
    evidence = {}
    for c in view:
        if c.get('part')!='Jira issue' or c['kind']!='note' or not c.get('line'):
            continue
        label = c['title'].rpartition(' · ')[-1]
        if label.lower() not in LABELS and c.get('basis')!='candidate':
            continue
        field = LABELS.get(label.lower(),'')
        text = c['summary']
        if EXCLUDED.search(text) or kb.SKIP.search(text):
            continue
        evidence.setdefault(c['source'],[]).append(dict(line=c['line'],field=field,
                 text=(field+': ' if field else '')+text))
    tickets=[]
    for c in view:
        if c.get('part')!='Jira issue' or not c.get('received'):
            continue
        key=c['source']
        similar=[dict(key=lookup[h['card']],matched=h['matched'],differences=h['differences'])
                 for h in c.get('suggestions',[]) if h['card'] in lookup]
        t=dict(key=key,title=c['title'].removeprefix(key+' · '),summary=c['summary'],
               status=c['basis'],date=c['date'],url=base+'/browse/'+key if base else '',
               similar=similar,duplicates=c.get('duplicates',[]),handlers=c.get('handlers',[]),
               evidence=sorted(evidence.get(key,[]),key=lambda x:x['line']))
        t['created']=c['received']
        t['updated']=c.get('changed',c['date'])
        for name in ('worklog','unassigned','priority','status_name','assignee','issue_type','attachments','attachments_enabled',
                     'investigation','jira_labels','handler','work_hours','elapsed_hours','excluded_resolution','evidence_digest'):
            if name in c:
                t[name]=c[name]
        raw={e['line']:e['text'] for name in ('thread','cause','resolution','verification')
             for e in t.get('investigation',{}).get(name,[])}
        for e in t['evidence']:
            if raw.get(e['line']) and raw[e['line']]!=e['text']:
                e['original']=raw[e['line']]
        tickets.append(t)
    return tickets


def candidate(ticket):
    """Extract observations. Never manufacture a fix from a Jira 'Done' field."""
    fields=[]
    for e in ticket['evidence']:
        text=e['text']
        if not e['field']:
            # Preserve an unstructured finding as reported evidence, pending a reviewer.
            if any(rx.search(text) for k,rx in kb.CUES if k in ('finding','action')):
                text='Reported context: '+text
            else:
                continue
        if text not in fields:
            fields.append(text)
    if not any(s.startswith('Scope:') for s in fields):
        scope=editor._scope(ticket['title']+' '+ticket['summary'])
        parts=[v for cat in ('system','market','organization','environment') for v in sorted(scope[cat])]
        if parts:
            fields.insert(0,'Scope: '+' / '.join(parts))
    if not any(s.startswith('Symptom:') for s in fields):
        fields.insert(0,'Symptom: '+ticket['title'])
    if not any(s.startswith(('Root cause:','Finding:','Resolution:','Workaround:')) for s in fields):
        # Use a short readable excerpt to help a senior complete sparse closure notes.
        summary=re.split('Jira resolution field',ticket['summary'])[0].strip()
        if summary and not EXCLUDED.search(summary) and summary != ticket['title']:
            fields.append('Reported context: '+summary)
    return '\n'.join(fields)


def active(rows):
    return [e['page'] for e in rows.values() if e.get('page') and not e.get('suspended')]


def _files(ticket):
    # Do not fold different file evidence into one unreviewed proposal.
    return tuple(sorted((f['id'],f['name'],f['size'],f.get('digest',''),
                         signature(f.get('excerpts',[]))) for f in ticket.get('attachments',[])))


def _source(ticket):
    # Worklog, assignment and poll timestamps do not affect wiki text.
    facts=[ticket['title'],ticket['summary'],ticket['evidence'],ticket.get('evidence_digest')]
    if ticket.get('attachments'):
        facts.append(_files(ticket))
    return signature(facts)


def mentioned_keys(key,text,sources):
    # A short Jira key can look like a component ID. Match this project, other
    # visible Jira records and explicit ticket references, not arbitrary SKUs.
    project=key.partition('-')[0]
    hits=set()
    for match in guide._KEY.finditer(text):
        name=match[0].upper()
        prefix=text[:match.start()].rstrip()
        if (name in sources or name.partition('-')[0]==project or
                re.search(r'(?i)(?:see|ticket|issue|jira|case|ref|参见|工单|参考)[:：# ]*$',prefix)):
            hits.add(name)
    return hits


def citations(key, text, sources):
    # Permit additional sources only in this project and only for eligible resolutions.
    mentioned=mentioned_keys(key,text,sources)
    return [key]+sorted(k for k in mentioned if k!=key and k in sources
                        and k.partition('-')[0]==key.partition('-')[0])


def challenges(text, key, comparisons):
    """The same counterexamples block a proposal and suspend an applied rule."""
    cards=[]
    for related in comparisons:
        for e in related['evidence']:
            if e['field'] in ('Finding','Root cause','Scope','Symptom','Verification'):
                cards.append(kb.card('note',related['title']+' · '+e['field'],
                    e['text'].partition(': ')[-1],related['key'],'Jira issue',e['line'],
                    tickets=[related['key']],basis='reported'))
    if not cards:
        return []
    report=editor.review(cards,as_rules(text),key+'.txt')
    return [dict(key=x['existing']['source'],reason=x['why']) for x in report['counterexamples']]


def issues(text, key, sources, prior, original, comparisons=(), revalidate=False):
    errors=[]
    attrs=[m for line in text.splitlines() if (m:=kb.ATTR.fullmatch(line.strip()))]
    labels={LABELS.get(m[1].lower()) for m in attrs if m[2].strip().lower().strip(' .。!！') not in
            {'unknown','pending','tbd','none','n/a','done','resolved','closed','fixed','ok','未确认','待确认','已解决','已处理','完成'}}
    for accepted, message in [
        ({'Scope'},'Specify the applicable scope, such as market and system.'),
        ({'Root cause','Finding','Resolution','Workaround'},'Add a supported finding, cause or resolution.'),
        ({'Verification'},'Record how the outcome was verified.')]:
        if not labels & accepted:
            errors.append(message)
    if text.strip()==prior.strip() and not revalidate:
        errors.append('No content changed. Explain the new information or reject this draft.')
    if EXCLUDED.search(text) or kb.SKIP.search(text):
        errors.append('Redact sensitive content before review.')
    stated=editor._scope(guide._field(text,{'scope','范围'}))
    actual=editor._scope(original)
    if any(actual[k] and v and not v.issubset(actual[k]) for k,v in stated.items()):
        errors.append('The proposed scope differs from this case. Check the market, environment and system.')
    unknown=mentioned_keys(key,text,sources) - set(citations(key,text,sources))
    if unknown:
        errors.append('Resolve unknown citations before applying: '+', '.join(sorted(unknown)))
    if len(text)>MAX_TEXT:
        errors.append('Shorten the article before application.')
    if any(len(line)>420 for line in text.splitlines()):
        errors.append('Split long claims into shorter lines for review.')
    # Challenge the proposed action against observed facts, including the original ticket.
    evidence=[]
    for number, line in enumerate(original.splitlines(),1):
        match=kb.ATTR.fullmatch(line)
        if match:
            evidence.append(kb.card('note','Case · '+match[1],match[2],key,'Jira issue',number,
                                    tickets=[key],basis='reported'))
    if evidence:
        try:
            review_text=as_rules(text)
            report=editor.review(evidence,review_text,key+'.txt')
            errors.extend(c['key']+' · '+c['reason'] for c in challenges(text,key,comparisons))
            # A cause recorded on this ticket is named, like one from another ticket.
            errors.extend((x['existing']['source']+' · ' if x['check']=='recorded cause' else '')+x['why']
                          for x in report.get('counterexamples',[]))
            errors.extend(x['detail'] for x in report.get('contradictions',[]))
        except ValueError:
            errors.append('Supply shorter, reviewable statements.')
    return list(dict.fromkeys(errors))


def check_draft(d,original,sources,comparisons):
    key=d['key']
    d['sources']=citations(key,d['text'],sources)
    d['issues']=issues(d['text'],key,sources,d['before'],original,comparisons,d.get('revalidate',False))


def as_rules(text):
    # A reviewer's instruction is checked as a rule, like a resolution.
    return re.sub(r'(?im)^(?:instruction|操作指引)\s*[:：]', 'Resolution:',text)


def comparisons_for(ticket,sources,text):
    """Prioritize distinct, in-scope recorded causes. Bound each editor comparison.

    Repeated reports of one cause must not fill all 40 slots ahead of a new
    exception. Explicit source links and the two recognized pricing risks come
    first, then similar symptoms. Prefer recent examples within each tier.
    """
    try:
        general=bool(editor.general_rules(editor.read_note(as_rules(text))))
    except ValueError:
        general=False
    pricing=bool(editor._PRICE_ACTION.search(text))
    if not (general or pricing):
        return []
    key=ticket['key']
    declared=set(citations(key,ticket.get('summary','')+' '+text,sources))
    project=key.partition('-')[0]
    restriction=guide._field(text,{'scope','范围'})
    scope=editor._scope(restriction or ticket['title'])
    required=guide._qualifiers(restriction,'')
    seen=editor.words(guide._seen(ticket))
    ranked=[]
    for other,item in sources.items():
        if other==key or other.partition('-')[0]!=project:
            continue
        causes=[e['text'] for e in item['evidence'] if e['field'] in ('Finding','Root cause')]
        if not causes:
            continue
        risk=pricing and any(editor._LATE.search(c) or editor._BUNDLED.search(c) for c in causes)
        if not (general or risk or other in declared):
            continue
        actual=guide._stated(item,('Scope',)) or item['title']+' '+item['summary']
        if editor._apart(scope,editor._scope(actual)):
            continue
        if required and not required.issubset({s.casefold() for s in guide._terms(guide._text(item))}):
            continue
        match=editor.overlap(seen,editor.words(guide._seen(item)))[0]
        priority=(other in declared,risk,match,item.get('updated',''),other)
        ranked.append((priority,tuple(c.casefold() for c in causes),item))
    result=[]
    distinct=set()
    for _,cause,item in sorted(ranked,reverse=True):
        if cause in distinct:
            continue
        distinct.add(cause)
        result.append(item)
        if len(result)==40:
            break
    return result


def make_draft(db,ticket,sources,old=None):
    key=ticket['key']
    old=old or {}
    page=old.get('page')
    text=candidate(ticket)
    before=page['text'] if page else ''
    draft=dict(key=key,title=ticket['title'],base=page['version'] if page else 0,
               rev=next_revision(db),text=text,before=before,sources=[key],messages=[])
    if old:
        # Keep prior feedback visible when new evidence supersedes the text being reviewed.
        draft['messages']=old['draft']['messages'][-80:]+[dict(role='agent',at=stamp(),
            text='The source changed. Recheck the new draft and any earlier reviewer instructions.')]
    if old.get('original')==text:
        # A change outside the excerpt still requires explicit reconfirmation.
        previous=old['draft']
        draft['text']=before if previous['status']=='rejected' and before else previous['text']
    elif before:
        # Keep human-authored instructions visible for the new review.
        extras=[line for line in before.splitlines() if
                re.match(r'(?i)^\s*(?:instructions?|操作指引)\s*[:：]',line) and line not in text.splitlines()]
        draft['text']='\n'.join([text]+extras)
    draft['revalidate']=bool(before)
    check_draft(draft,text,sources,comparisons_for(ticket,sources,draft['text']))
    draft['status']='held' if draft['issues'] else 'pending'
    row=dict(source=_source(ticket),original=text,draft=draft,page=page,suspended=bool(page))
    snapshot_draft(db,draft,'CaseRelay','refresh' if old else 'drafted')
    event(db,'CaseRelay',key,'updated draft' if old else 'drafted',
          'Source changed. Prior approval does not carry forward.' if old else
          'Resolved Jira ticket. Review required.',draft['rev'])
    row['dependencies']={k:_source(sources[k]) for k in draft['sources'][1:]}
    return row


def recheck_publication(db,row,ticket,sources):
    """Withdraw challenged advice without discarding a reviewer's replacement.

    The article remains in reviewer history while its source is eligible.
    Neither removal of the counterexample nor a rejected correction publishes
    anything. Always require a fresh approval followed by explicit application.
    """
    page=row.get('page')
    if not page or (row.get('suspended') and not row.get('challenges')):
        return
    key=ticket['key']
    found=challenges(page['text'],key,comparisons_for(ticket,sources,page['text']))
    if row.get('challenges',[])==found:
        return
    newly_suspended=not row.get('suspended')
    row.update(suspended=True,challenges=found)
    row.pop('approval',None)
    d=row['draft']
    reopen=newly_suspended and d['status'] in ('applied','rejected')
    if reopen:
        d.update(text=page['text'],before=page['text'],base=page['version'])
    d['revalidate']=True
    check_draft(d,row['original'],sources,comparisons_for(ticket,sources,d['text']))
    if reopen or d['status'] not in ('returned','rejected'):
        d['status']='held' if d['issues'] else 'pending'
    d['rev']=next_revision(db)
    if reopen:
        snapshot_draft(db,d,'CaseRelay','reopen')
    # The event and discussion outlive a counterexample. Keep its identity and
    # claim only in replaceable fields that are re-evaluated on the next sync.
    note=('A resolved case challenges the published instruction. Guidance is suspended for review.'
          if newly_suspended else
          'The evidence challenging this publication changed. Review and apply before reuse.')
    d['messages']=d['messages'][-80:]+[dict(role='agent',at=stamp(),text=note)]
    event(db,'CaseRelay',key,'suspended' if newly_suspended else 'rechecked',note,d['rev'])
    put(db,key,row)


def recheck(db,row,ticket,sources):
    """Show a challenge from a ticket that was resolved after this draft was written.

    Without this the draft stays pending with no issue listed and approval is refused with
    no visible reason. An approval given before the new evidence does not carry forward.
    """
    d=row['draft']
    if d['status'] not in ('pending','held','approved','returned','rejected'):
        return
    before=list(d['issues'])
    check_draft(d,row['original'],sources,comparisons_for(ticket,sources,d['text']))
    if d['issues']==before:
        return
    if d['status'] not in ('returned','rejected'):
        d['status']='held' if d['issues'] else 'pending'
    row.pop('approval',None)
    d['messages']=d['messages'][-80:]+[dict(role='agent',at=stamp(),
        text='Other resolved tickets changed. The checks on this draft were run again.')]
    d['rev']=next_revision(db)
    put(db,d['key'],row)
    event(db,'CaseRelay',d['key'],'rechecked','Other resolved tickets changed. Review the draft again.',d['rev'])


def refresh(home, view, stats, publish):
    """Stage only new resolution evidence. Never auto-approve and never modify Jira."""
    tickets=tickets_from(view)
    selected={t['key']:t for t in tickets if t['status']=='resolved' and not t.get('excluded_resolution')}
    with transaction(home,True,True) as db:
        feedback_queue.prune(db, {t["key"] for t in tickets})
        replay.remember(db,tickets)
        old=records(db)
        # First refresh of a legacy profile always checks applied rules. Later
        # polls skip the editor when the set of eligible evidence is identical.
        db.execute('CREATE TABLE IF NOT EXISTS checked_evidence (id INTEGER PRIMARY KEY, digest TEXT NOT NULL)')
        last=db.execute('SELECT digest FROM checked_evidence WHERE id=1').fetchone()
        digest=signature({k:(_source(t),t['updated']) for k,t in selected.items()})
        changed=not last or last[0]!=digest
        gone=old.keys()-selected.keys()
        # Withdraw dependent articles as well. Do not keep secondary copies of
        # revoked issue excerpts in historical editions or reviewer threads.
        for key,entry in old.items():
            if any(k not in selected for k in entry.get('dependencies',{})):
                gone.add(key)
        for key in gone:
            for table in ('cases','editions','events','draft_revisions'):
                db.execute('DELETE FROM '+table+' WHERE key=?',(key,))
            del old[key]
        if gone:
            event(db,'CaseRelay','', 'withdrawn',f'{len(gone)} sources no longer eligible.',0)
        made=0
        # Only identical statements in the same project/scope can collapse.
        known={}
        for key,r in old.items():
            if key in selected and r['source']==_source(selected[key]) and r['draft']['status']!='rejected':
                known.setdefault((key.partition('-')[0],r['original'],_files(selected[key])),key)
        for key,ticket in sorted(selected.items()):
            prior=old.get(key)
            if (prior and prior['source']==_source(ticket) and
                    all(_source(selected[k])==sig for k,sig in prior.get('dependencies',{}).items())):
                if changed:
                    recheck_publication(db,prior,ticket,selected)
                    recheck(db,prior,ticket,selected)
                continue
            label=(key.partition('-')[0],candidate(ticket),_files(ticket))
            if label in known and not prior:
                # A separate source stays accessible in history. Do not create another
                # review for identical content. The remaining source is reconsidered
                # next sync if its original leaves the permitted window.
                continue
            row=make_draft(db,ticket,selected,prior)
            if prior:
                # Historical editions and past messages may still reference these sources.
                for link in prior.get('dependencies',{}):
                    row['dependencies'][link]=_source(selected[link])
            put(db,key,row)
            known[label]=key
            made+=1
        stats['wiki_proposals']=made
        db.execute('INSERT OR REPLACE INTO checked_evidence VALUES(1,?)',(digest,))
        db.execute('INSERT OR REPLACE INTO meta VALUES(1,?,?)',(signature(view),stats['as_of']))
        publish()


def clean(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError('Provide a nonempty entry within the length limit.')
    if (kb.SKIP.search(value) or EXCLUDED.search(value) or
            any(ord(ch)<32 and ch not in '\n\r\t' for ch in value)):
        raise ValueError('Use only redacted text. Remove personal addresses, links, secrets and SQL.')
    return value.strip()


def apply_action(db, row, ticket, actor, action, p, sources):
    """One transaction, exact revision, explicit confirmation and a recorded reason."""
    d=row['draft']
    key=d['key']
    if type(p.get('rev'))!=int or d['rev']!=p['rev']:
        raise ValueError('A newer version exists. Refresh and inspect its changes.')
    if d['status'] in ('applied','rejected') and action!='reopen':
        raise ValueError('Open a fresh revision before changing this decision.')
    if d['status']=='stale':
        raise ValueError('A new review is required.')
    lang=p.get('lang','en')
    why=clean(p.get('reason'),300) if action in DECISIONS else ''
    prior_text=d['text']
    if action=='reopen':
        if d['status'] not in ('applied','rejected'):
            raise ValueError('This proposal is already open.')
        page=row.get('page')
        d.update(base=page['version'] if page else 0,before=page['text'] if page else '',
                 text=page['text'] if page and not row.get('suspended') else d['text'],
                 revalidate=bool(row.get('suspended')),status='returned')
        check_draft(d,row['original'],sources,comparisons_for(ticket,sources,d['text']))
        if d['revalidate'] and not d['issues']:
            d['status']='pending'
    elif action in ('feedback','revise','edit','model_edit','agent_reply','agent_revision'):
        message=clean(p.get('text'),MAX_TEXT if action in ('edit','model_edit','agent_revision') else 1000)
        changed=False
        if action in ('agent_reply','agent_revision'):
            reply=message if action=='agent_reply' else 'Agent proposed new wording. Please review the complete change.'
            if action=='agent_revision':
                changed=d['text']!=message
                d['text']=message
        else:
            if action!='edit':
                note=clean(p.get('prompt','Model suggestion'),1000) if action=='model_edit' else message
                d['messages'].append(dict(role='senior',text=note,actor=actor,at=stamp()))
            if action=='feedback':
                reply=guide.discuss(d,ticket,message,lang)
            elif action=='revise':
                new,reply=guide.rewrite(d,ticket,message,lang)
                changed=d['text']!=new
                d['text']=clean(new,MAX_TEXT)
            else:
                changed=d['text']!=message
                d['text']=message
                if action=='model_edit':
                    reply='已将模型建议保存为草稿，请重新审核。' if lang=='zh' else 'Model suggestion saved as a draft. Review the changes before approval.'
                else:
                    reply='已保存手动修改，请再次审核。' if lang=='zh' else 'Manual revision saved. Review it again before approval.'
        d['messages'].append(dict(role='agent',text=reply,at=stamp()))
        check_draft(d,row['original'],sources,comparisons_for(ticket,sources,d['text']))
        if d['issues']:
            d['status']='held'
        elif d['status']!='returned' or changed:
            d['status']='pending'
        why='Draft changed. A new decision is required.' if changed else 'Discussion recorded. No edit applied.'
    elif action in ('return','reject'):
        d['status']='returned' if action=='return' else 'rejected'
        d['messages'].append(dict(role='senior',text=why,actor=actor,at=stamp()))
    elif action in ('approve','apply'):
        required='pending' if action=='approve' else 'approved'
        check_draft(d,row['original'],sources,comparisons_for(ticket,sources,d['text']))
        if d['status']!=required or d['issues'] or row['source']!=_source(ticket):
            raise ValueError('Review the latest evidence and clear outstanding issues first.')
        if action=='approve':
            d['status']='approved'
            row['approval']=signature([row['source'],d['base'],d['text']])
        else:
            if row.get('approval')!=signature([row['source'],d['base'],d['text']]):
                raise ValueError('Approved text or evidence changed. A new review is required.')
            version=next_publication(db)
            page=dict(key=key,title=d['title'],version=version,edition_id=uuid4().hex,text=d['text'])
            db.execute('INSERT INTO editions VALUES(?,?,?)',(key,version,dump(page)))
            row.update(page=page,suspended=False)
            row.pop('challenges',None)
            d['status']='applied'
    else:
        raise ValueError('This action is unavailable.')
    if action in ('agent_reply','agent_revision'):
        d['messages'][-1]['actor']=actor
    if d['status']!='approved':
        row.pop('approval',None)
    row.setdefault('dependencies',{}).update({k:_source(sources[k]) for k in d['sources'][1:]})
    d['rev']=next_revision(db)
    if prior_text!=d['text'] or action in ('reopen','apply'):
        snapshot_draft(db,d,actor,action,row.get('page'))
    put(db,key,row)
    event(db,actor,key,action,why,d['rev'])


def dispatch(home,actor,reviewer,action='state',payload=None,jira_base=None,agent=False,*,suggestion=None,lookup=None):
    """Return one coherent desk view, no senior notes in the analyst channel."""
    p=payload or {}
    change=action not in ('state','ask','brief','history','inbox')
    if action in ('agent_reply','agent_revision'):
        if not agent:
            raise ValueError('Agent responses require the local prompt bridge.')
    elif change and (agent or (not reviewer and action!='submit_item')):
        raise ValueError('Reviewer access required. Assignment stays manual in Jira.')
    with transaction(home,change) as db:
        meta=db.execute('SELECT snapshot,as_of FROM meta WHERE id=1').fetchone()
        view=kb.load_index(Path(home)/'CaseRelay.html')
        if not meta or meta[0]!=signature(view):
            raise ValueError('The workspace snapshot changed. Run another complete sync.')
        tickets=tickets_from(view,jira_base)
        by_key={t['key']:t for t in tickets}
        label_rules=tagging.policy(home)
        for t in tickets:
            t['labels']=tagging.classify(t,label_rules)
        directory=pricers.directory(view)
        rows=records(db)
        if action=='inbox':
            if not agent:
                raise ValueError('The feedback queue requires an authorized agent.')
            return [dict(key=d['key'],rev=d['rev'],status=d['status'],
                         feedback=bool(d['messages']),last_role=d['messages'][-1]['role'] if d['messages'] else '')
                    for d in sorted((row['draft'] for row in rows.values()),key=lambda x:-x['rev'])
                    if d['status'] in ('pending','returned','held')]
        key=p.get('key','')
        feedback_change=action in ('submit_item','respond_item')
        if action!='state' and not feedback_change and key not in by_key:
            raise ValueError('Select a ticket in the current snapshot.')
        if feedback_change:
            item_id=feedback_queue.change(db,actor,action,p,by_key,meta[1],suggestion)
        elif change:
            if key not in rows:
                raise ValueError('No open wiki proposal for this ticket.')
            sources={k:t for k,t in by_key.items() if t['status']=='resolved' and not t.get('excluded_resolution')}
            if action=='model_edit' and p.get('origin'):
                origin=p['origin']
                if not any(f['id']==origin['id'] and f['key']==key and f['rev']==origin['rev']
                           and not f.get('archived_version')
                           and f['status'] in ('new','planned') for f in feedback_queue.visible(db,actor,True)):
                    raise ValueError('Feedback changed. Read the latest reply and request a new preview.')
            apply_action(db,rows[key],by_key[key],actor,action,p,sources)
        wiki=active(rows)
        if action=='history':
            return [json.loads(r[0]) for r in db.execute(
                'SELECT body FROM editions WHERE key=? ORDER BY version DESC',(key,))] if reviewer else []
        prepared=guide.prepare(tickets,wiki)
        for t in tickets:
            if t['key']==key or (t['status']=='open' and action!='brief'):
                t.update(guide.advise(t,tickets,prepared))
                t['steps_zh']=guide.advise(t,tickets,prepared,'zh')['steps']
                if t['status']=='open':
                    t['next_question']=replay.next_question(t,prepared,by_key)
            else:
                t.update(steps=[],guidance=[])
        for t in tickets:
            if 'attachments' in t:
                t['attachments']=[{k:v for k,v in f.items() if k not in ('digest','mime')} for f in t['attachments']]
        if action=='brief':
            target=by_key[key]
            refs=[h['key'] for h in target['similar']+target['duplicates']]
            refs.extend(k for h in target['handlers'] for k in h['keys'])
            refs.extend(r['key'] for r in target['guidance'])
            if (reviewer or agent) and key in rows:
                refs.extend(rows[key]['draft']['sources'][1:])
            result=dict(ticket=target,references=[by_key[k] for k in kb.uniq(refs) if k in by_key],
                        as_of=meta[1],assignment='manual only')
            if (reviewer or agent) and key in rows:
                result['proposal']=rows[key]['draft']
            return result
        drafts=review_drafts(db,rows) if reviewer and not agent else []
        drafts.sort(key=lambda x:(x['status'] in ('applied','rejected'),-x['rev']))
        log=[]
        if reviewer:
            for r in db.execute('SELECT at,actor,key,event,reason,rev FROM events ORDER BY id DESC LIMIT 500'):
                log.append(dict(zip(('at','actor','key','event','reason','rev'),r)))
        state=dict(demo=False,actor=actor,reviewer=reviewer,as_of=meta[1],tickets=tickets,
                   wiki=wiki,drafts=drafts,log=log,pricers=directory)
        if reviewer and not agent:
            state['clusters']=replay.clusters(drafts)
            selected=p.get('replay_key')
            if isinstance(selected,str) and selected in rows:
                state['replay']=replay.compare(rows[selected]['draft'],tickets,db)
        if not agent:
            state['submissions']=feedback_queue.visible(db,actor,reviewer)
        if feedback_change:
            state['item_id']=item_id
        if action=='ask':
            text=clean(p.get('text'),1500)
            lang=p.get('lang','en')
            state['answer']=(attachments.answer(tickets,key,text,lang) or
                             pricers.answer(directory,text,lang,ticket=by_key[key]) or
                             tagging.answer(by_key[key],text,lang) or
                             guide.answer(by_key[key],tickets,text,lang))
        if lookup is not None:
            lookup(state,view,db)
        return state
