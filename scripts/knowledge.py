"""Portable CaseRelay knowledge builder. All ticket and SQL text is inert input."""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from contacts import contacts
from sql_catalog import extract_sql,table_mentions

REF=Path(__file__).resolve().parents[1]/'references'
MAX=8*1024*1024
SYS=re.compile(r'(?i)(?<![A-Za-z0-9])(?:ERP|CRM|PIM|OMS|POS|WMS|SCM|BI)(?![A-Za-z0-9])')
CASE=re.compile(r'(?i)(?<![A-Z0-9])(?:[A-Z]{2,10}-\d{2,10}|(?:REQ|INC[A-Z]{0,4}|WO[A-Z]{0,4}|CS)\d{8,20})(?![A-Z0-9])')
SKIP=re.compile(r'(?i)password|api[_-]?key|private key|credential|bearer\s|secret|access[_-]?token|connection_string|密码|密钥|https?://|(?:\+?\d[- .]){5}')
ATTR=re.compile(r'(?i)^(symptom|finding|root cause|diagnosis|workaround|verification|resolution|fix|observation|exception|scope|limitation|next check|现象|结论|根因|处理方法|修复|验证|注意事项|例外|范围)\s*[:：]\s*(.+)$')
DB=re.compile(r'(?im)^\s*(?:database(?: name)?|数据库(?:名)?|库名)\s*[:：=]\s*([A-Za-z_][\w$-]{0,70})\s*$')
STOP=set('a an and are as at by can case check do does for from get had has have how i in is it may of on or our should than that the this to two was we what where which who why will with would your'.split())
INDEX_FORMAT='<meta name="caserelay-format" content="jira-v1">'
INDEX_START='<script type="application/json" id="kb-data">'
INDEX_END='</script>'
SAMPLE_TITLE='<title>CaseRelay · Synthetic demo</title>'
CHANGES_START='<script type="application/json" id="kb-changes">'
LOG_DAYS,LOG_ITEMS=400,200
SIGNED=('title','summary','warning','basis','system','scope','date','path','name','role','db','sql','tables','tickets')


def uniq(items):
    return list(dict.fromkeys(items))


def scrub(s,n=360):
    s=' '.join(str(s).split())
    s=re.sub(r'[^\s<>]*@[^\s<>]*','[address omitted]',s)
    s=re.sub(r'\b(?:\+?\d[ -]?){10,}\b','[number omitted]',s)
    return s[:n]


def alias(s):
    text=s.casefold()
    # For ranking only. Never alter the claim, contact or query display.
    for key,val in [('定价日期',' pricedate '),('定价人',' pricer '),('对接人',' contact '),('定价',' pricing '),('价格',' price '),('成本',' cost '),('报价',' quote '),('渠道',' channel '),('缺失',' missing '),('没有',' missing '),('历史',' historical '),('负责人',' owner '),('联系人',' contact '),('数据库',' database '),('表名',' table '),('物料',' material '),('重复',' duplicate ')]:
        text=text.replace(key,val)
    return {s for s in re.findall(r'[a-z0-9_]+(?:[.-][a-z0-9_]+)*|[\u3400-\u9fff]{2,}',text) if s not in STOP and len(s)>1}


def search(cards,q,k=5):
    terms=alias(q)
    who=bool(terms & {'who','owner','focal','pricer','contact','responsible','handles','poc','pic','referral','responder','担当','谁'}) or '谁' in q or bool(re.search(r'\bwho\b',q,re.I))
    wants_sql=bool(terms & {'sql','query','queries','table','tables','database','schema','column','template'})
    if who and not wants_sql:
        cards=[c for c in cards if c['kind']=='contact']
        role='price' if 'pricer' in terms else 'cost' if 'cost' in terms and 'price' not in terms else None
        if role:
            cards=[c for c in cards if c.get('role')==role]
        systems={x.upper() for x in SYS.findall(q)}
        if systems:
            cards=[c for c in cards if c['system'].upper() in systems]
        terms.add('contact')
    if wants_sql:
        cards=[c for c in cards if c['kind']=='query' or c.get('tables') or c.get('db')]
        terms.add('sql')
    groups=[]
    for c in cards:
        a=alias(' '.join(str(c.get(t,'')) for t in ('title','name','system','scope','role','db','path','kind','basis'))+' '+' '.join(c['tables']+c['tickets']))
        if c['kind']=='contact':
            if c.get('role')=='price':a.add('pricer')
        if c['kind']=='query':a.add('sql')
        b=alias(c['summary']+' '+c.get('sql','')+' '+c['source'])
        groups.append((a,b))
    counts=Counter(w for a,b in groups for w in (a|b)&terms)
    scored=[]
    for c,(a,b) in zip(cards,groups):
        hits=(a|b)&terms
        for term in terms:
            if len(term)>3 and term in ' '.join(c['tables']).casefold():
                hits.add(term)
        meaningful=terms-{'contact','who','owner','focal','person','handles','responsible','poc','pic','responder','find','show','get','sql','query','queries','table','tables','database','schema','column','template','lookup','please','name','give','me','past','previous','saved','list'}
        if not hits or ((who or wants_sql) and meaningful and not hits & meaningful):
            continue
        value=sum((2 if w in a else 1)*math.log(1+(len(cards)+1)/(1+counts[w])) for w in sorted(hits))
        if c.get('basis')=='explicit' and who:value*=1.12
        if c.get('verb')=='SELECT':value*=1.08
        if c.get('db') and 'database' in terms:value*=1.45
        if c.get('basis')=='former':
            value*=0.7
        scored.append((value,dict(c,matched=sorted(hits))))
    scored.sort(key=lambda x:(x[0],x[1]['date'],x[1]['id']),reverse=True)
    return [c for _,c in scored[:k]]


def card(kind,title,summary,source,part,line,day='',system='',scope='',tickets=None,**extra):
    fields=dict(kind=kind,title=title,summary=summary,source=source,part=part,line=int(line),date=day,
                system=system,scope=scope,tickets=tickets or [],tables=[],related=[])
    fields.update(extra)
    fields.setdefault('path',' / '.join([system or 'Unassigned',{'query':'SQL reference','contact':'Contacts','note':'Investigations'}[kind],scope or title]))
    fields['id']=hashlib.sha256(json.dumps(fields,sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:14]
    return fields


def clean_sql_text(s):
    # Strip smart quotes around a single-line SELECT copied from a ticket.
    return re.sub(r'(?im)^([ \t]*)“((?:select|with)\s+[^\r\n]+?)”[ \t]*$',r'\1\2',s)


def from_source(src,part,text,day='',subject='',sqlfile=False,review=None):
    rows=[]
    ident=uniq(t.upper() for t in CASE.findall(src+' '+subject))
    code=uniq(t.upper() for t in SYS.findall(subject))
    system=code[0] if len(code)==1 else ''
    meta=review or {}
    if meta.get('day'): day=meta['day']
    if meta.get('system'): system=meta['system']
    if not sqlfile:
        for e in contacts(text):
            name=e['name']
            if SKIP.search(e['evidence']) or not name or '@' in name: continue
            desc=scrub(e['evidence'])
            rows.append(card('contact',name+' · '+e['role'],desc,src,part,e['line'],day,
                             e['system'] or system,e['scope'],ident,name=name,role=e['role'],basis=e['basis'],
                             warning='Verify assignment and scope. An action or referral does not establish ownership.'))
        for n,line in enumerate(text.splitlines(),1):
            key=ATTR.fullmatch(line.strip())
            if key and not SKIP.search(line) and len(line)<480 and not re.search(r'(?i)\b(?:select|insert|delete|alter|update|drop|create)\b.*\b(?:into|from|table|set)\b',line):
                rows.append(card('note',scrub(subject or src,120)+' · '+key[1],scrub(key[2],480),src,part,n,day,system,'',ident,
                                 basis='reported',warning='Reported in source. Verify independently before adding to an SOP.'))
    names=uniq(DB.findall(text))
    db=names[0] if len(names)==1 else ''
    for n,line in enumerate(text.splitlines(),1):
        named=table_mentions(line)
        if named:
            rows.append(card('note','Table reference',', '.join(named),src,part,n,day,system,'',ident,tables=named,db=db,basis='declared',warning='Source declaration. Confirm catalog and environment.'))
    if db and not sqlfile:
        rows.append(card('note','Database reference',db,src,part,text[:DB.search(text).start(1)].count('\n')+1,day,system,'',ident,db=db,basis='declared',warning='Database named in the source. Connection and environment unverified.'))
    for q in extract_sql(clean_sql_text(text),standalone=sqlfile):
        if len(q['sql'])>50000 or SKIP.search(q['sql']): continue
        tables=q['tables']
        if not sqlfile and not tables: continue
        name=q['kind']+' · '+(tables[0] if tables else 'Unresolved object')
        warning='Historical template only. Verify environment, schema, scope and permissions.'
        if q['kind']!='SELECT' or re.search(r'(?i)\b(?:insert|delete|update|into|drop|merge|group_concat|execute|call|copy|truncate)\b',q['sql']):
            warning='Review only. Potential write or generated SQL. No execution or approval implied.'
        if not q['complete'] or not tables: warning+=' Partial or unresolved statement.'
        if meta.get('warning'): warning=meta['warning']+' '+warning
        rows.append(card('query',name,meta.get('summary') or 'Source-derived SQL pattern. Literal values are omitted where recognized.',src,part,q['line'],day,system,meta.get('scope',''),ident,
                         tables=tables,db=q['database'] or db or meta.get('db',''),sql=q['sql'],verb=q['kind'],complete=q['complete'],
                         warning=warning,basis='source'))
    return rows


def link(cards):
    # Related items share an observable link. A graph edge never certifies a cause.
    by_key=defaultdict(list)
    for c in cards:
        keys=['source:'+c['source']]+['ticket:'+t for t in c['tickets']]+['table:'+t for t in c['tables']]
        if c.get('sql'):keys.append('shape:'+c.get('db','')+'|'+c['sql'])
        if c.get('system'):keys.append('system:'+c['system'])
        for k in keys:by_key[k].append(c['id'])
    scores=defaultdict(Counter)
    for k,ids in by_key.items():
        # Broad topics can have many links. Retain the newest examples only.
        weight={'shape':10,'source':5,'ticket':7,'table':6,'system':1}[k.partition(':')[0]]
        for i in ids:
            for other in ids[:25]:
                if other!=i:scores[i][other]+=weight
    for c in cards:
        c['related']=[i for i,_ in scores[c['id']].most_common(8)]
    return cards


def read_text_source(f,extensions):
    if f.is_symlink() or not f.is_file() or f.suffix.lower() not in extensions:
        raise ValueError('Select an approved source with a supported file extension.')
    if f.stat().st_size>MAX:raise ValueError('Text file exceeds 8 MiB.')
    return f.read_text(encoding='utf-8-sig')


def excerpt(f,part,start,count):
    if not 1 <= count <= 80 or start < 1:raise ValueError('Use a positive first line and 1 to 80 lines.')
    if part!='file':raise ValueError('The only supported part is file.')
    txt=read_text_source(f,('.txt','.sql','.md'))
    return _display_lines(txt.splitlines(),start,count)


def _display_lines(lines,start,count):
    if start>len(lines):raise ValueError('Line out of range.')
    return {str(n):('[omitted]' if SKIP.search(lines[n-1]) else scrub(lines[n-1],500)) for n in range(start,min(len(lines)+1,start+count))}


# Pass only selected, line-numbered evidence to the reviewing agent. The
# proposed snippets never become automatically approved instructions.
CUES=[
 ('routing',r'\b(?:pricer|focal(?:\s+point)?|owner|responsible for|assigned to|reach out to|check with|please contact|confirmed by|price maintained by|no longer|from the .*? team)\b|对接人|负责人|不再负责|请联系|接口人|请找|转交'),
 ('finding',r'\b(?:confirmed (?:that|a|the)|root cause|caused by|could not reproduce|reproduced|the issue was|already maintained|by design|takes? precedence|not fully synchronized|the current .*? logic|is missing|missing cost|no standalone cost)\b|根因|因为|已确认|排查|无法复现|缺少|缺失'),
 ('action',r'\b(?:deployed to|verified|was resolved|fixed by|rolled back|closed after|do not|only delet\w+|please verify|succeeded|workaround|deprecated|supersedes|incorrect .*? price)\b|已部署|已修复|已验证|已解决|回滚|不要|仅限|已更新|已失效')]
CUES=[(k,re.compile(t,re.I)) for k,t in CUES]


def candidates(f):
    txt=read_text_source(f,('.txt','.md'))
    seen=set()
    for line,raw in enumerate(txt.splitlines(),1):
        if len(raw)>1500 or SKIP.search(raw):continue
        note=scrub(raw,420)
        tags=[k for k,rx in CUES if rx.search(note)]
        if tags and note.casefold() not in seen:
            seen.add(note.casefold())
            yield dict(part='file',line=line,cues=tags,snippet=note)


def reviews(path):
    if not path:return []
    with open(path,encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f,strict=True))


def compile_cards(folder,annotations=None):
    if not folder.is_dir():raise ValueError('Supply an input directory.')
    material=[p for p in sorted(folder.rglob('*')) if p.is_file() and p.suffix.lower() in ('.sql','.md','.txt') and not p.is_symlink() and folder.resolve() in p.resolve().parents]
    if not material:raise ValueError('No supported sources.')
    extras=reviews(annotations)
    manifests={r['source']:r for r in extras if r['kind']=='metadata'}
    if len(manifests)!=sum(1 for r in extras if r['kind']=='metadata'):raise ValueError('Ambiguous metadata rows.')
    for row in manifests.values():
        if row.get('day'):date.fromisoformat(row['day'])
    cards=[];seen=set();parts={};dupes=0
    for f in material:
        key=f.relative_to(folder).as_posix()
        txt=read_text_source(f,('.txt','.md','.sql'))
        parts[(key,'file')]=txt
        # Only collapse exact copies that refer to the same case. Preserve
        # distinct sources with annotations, version labels or different keys.
        ticket_keys=tuple(sorted(CASE.findall(key.upper())))
        fingerprint=(ticket_keys,f.suffix.lower(),hashlib.sha256(txt.encode()).digest())
        if ticket_keys and key not in manifests:
            if fingerprint in seen:
                dupes+=1
                continue
            seen.add(fingerprint)
        sqlfile=f.suffix.lower()=='.sql'
        title=day=''
        if not sqlfile:
            head=txt.splitlines()[:2]
            if head and head[0].startswith('Title:') and not SKIP.search(head[0]):
                title=scrub(head[0][6:],110)
            if len(head)>1 and re.fullmatch(r'Date:\s*\d{4}-\d{2}-\d{2}',head[1]):
                day=date.fromisoformat(head[1][5:].strip()).isoformat()
        cards.extend(from_source(key,'file',txt,day,title,sqlfile=sqlfile,review=manifests.get(key)))
    for r in extras:
        if r['kind']=='metadata':
            if (r['source'],'file') not in parts:raise ValueError('Unknown metadata source')
            continue
        if r['kind'] not in ('contact','note'):raise ValueError('Unsupported annotation type.')
        anchor=parts.get((r['source'],r['part']),'').splitlines()
        n=int(r['line'])
        if not (0<n<=len(anchor) and r['match'].strip() and r['match'].casefold() in anchor[n-1].casefold()):
            raise ValueError('Evidence changed. Review '+r['source']+' / '+r['part']+' line '+str(n))
        if r.get('day'):date.fromisoformat(r['day'])
        if r['kind']=='contact' and (r['role'] not in ['system','price','cost'] or not r['name'] or r['basis'] not in ['explicit','action','referral','former','case contact','reported pricer']):
            raise ValueError('Missing contact basis or invalid role.')
        if any(SKIP.search(r.get(field,'')) for field in ['summary','title','name']): raise ValueError('Review sensitive annotation.')
        links=uniq(s.upper() for s in CASE.findall(r['source']+' '+r.get('tickets','')))
        cards.append(card(r['kind'],r['title'],r['summary'],r['source'],r['part'],n,r['day'],r['system'],r['scope'],links,
                          name=r['name'],role=r['role'],basis=r['basis'],warning=r['warning'],path=r['path'] or r['system']+' / '+r['scope']))
    cards=arrange(cards)
    return cards,dict(files=len(material),duplicates=dupes,**dict(Counter(c['kind'] for c in cards)))


def arrange(cards):
    cards=list({c['id']:c for c in cards}.values())
    cards.sort(key=lambda c:(c['date'],c['kind']!='query'),reverse=True)
    assignment_groups=defaultdict(list)
    def assignment_key(c):return tuple(c[k].casefold() for k in ('role','scope','system'))
    for c in cards:
        if c['kind']=='contact':assignment_groups[assignment_key(c)].append(c)
    for c in cards:
        if c['kind']!='contact':continue
        c['warning']=c.get('original_warning',c.get('warning',''))
        c['original_warning']=c['warning']
        same=assignment_groups[assignment_key(c)]
        former=[d for d in same if d['name'].casefold()==c['name'].casefold() and d['basis']=='former']
        if c['basis']=='former' or any(not d['date'] or not c['date'] or d['date']>=c['date'] for d in former):
            c['warning']='Historical role, withdrawal reported. Do not route without new confirmation. '+c['warning']
        elif c['basis']=='explicit' and any(d['name']!=c['name'] and d['basis']=='explicit' for d in same):
            c['warning']='Multiple names for this scope. Confirm current responsibility. '+c['warning']
    return link(cards)


def load_index(path):
    text=path.read_text(encoding='utf-8')
    if INDEX_FORMAT not in text or INDEX_START not in text: raise ValueError('Select a current CaseRelay index. Rebuild older indexes from approved Jira sources.')
    data=json.loads(text.split(INDEX_START,1)[1].split(INDEX_END,1)[0])
    if not isinstance(data,list): raise ValueError('Invalid index data.')
    if not all(isinstance(c,dict) and all(k in c for k in ['title','kind','id','date','tickets','summary','tables','source','part','line','basis','system','scope','related']) for c in data):
        raise ValueError('Invalid or incomplete knowledge card')
    return data


def write_index(cards,out,replace,sample=False,relay=None,changes=None):
    if out.suffix.lower()!='.html':raise ValueError('Use .html for output.')
    if out.exists() and (not replace or out.is_symlink()):raise ValueError('Choose a new output, or --replace for your own generated report.')
    if out.exists():load_index(out)
    template=(REF/'explorer.html').read_text(encoding='utf-8')
    template=template.replace('<head>','<head>\n'+INDEX_FORMAT,1)
    if sample:template=template.replace('Private · offline','Synthetic demo').replace('CaseRelay · Knowledge index','CaseRelay · Synthetic demo')
    if relay:
        data=json.dumps(relay,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
        template=template.replace('id="relay-meta">{}</script>', 'id="relay-meta">'+data+'</script>')
    if changes:
        slot=CHANGES_START+'[]'+INDEX_END
        if template.count(slot)!=1:raise ValueError('Invalid template')
        data=json.dumps(changes,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
        template=template.replace(slot,CHANGES_START+data+INDEX_END)
    if template.count('__DATA__')!=1:raise ValueError('Invalid template')
    payload=json.dumps(cards,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=out.parent,delete=False) as stream:
            tmp=Path(stream.name)
            stream.write(template.replace('__DATA__',payload))
        os.replace(tmp,out)
    finally:
        if tmp and tmp.exists():tmp.unlink()


def record_key(c):
    # A record is identified by where it came from, so reworded evidence counts as a change.
    slot='issue' if c.get('received') else c.get('name') or (c.get('verb','')+':'+','.join(c['tables']) if c['kind']=='query' else c['title'].rpartition(' · ')[2])
    return hashlib.sha256(json.dumps([c['kind'],c['source'],c['part'],c['line'],slot],ensure_ascii=False).encode()).hexdigest()[:14]


def _values(c,sources):
    fields={name:c.get(name) for name in SIGNED}
    fields['closest match']=[sources.get(s.get('card'),'') for s in c.get('suggestions') or []]
    return fields


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _total(entry,name):
    return len(entry[name])+entry.get('more',{}).get(name,0)


def load_changes(path):
    text=path.read_text(encoding='utf-8')
    if CHANGES_START not in text:return []
    data=json.loads(text.split(CHANGES_START,1)[1].split(INDEX_END,1)[0])
    if not isinstance(data,list) or not all(isinstance(e,dict) and isinstance(e.get('day'),str) for e in data):
        raise ValueError('Invalid change log.')
    return data


def track(before,log,after,day,at,event):
    """Fold one edition into the daily change log.

    The log keeps net changes for each day. It names only records that still
    exist. A removed record is counted and its wording is dropped.
    """
    date.fromisoformat(day)
    old={};new={}
    for c in before:old.setdefault(record_key(c),c)
    for c in after:new.setdefault(record_key(c),c)
    was={c['id']:c['source'] for c in before};now={c['id']:c['source'] for c in after}
    def describe(k,fields=None):
        c=new[k]
        d=dict(key=k,id=c['id'],kind=c['kind'],title=scrub(c['title'] or c.get('name',''),120),source=c['source'],line=c['line'])
        if fields:d['fields']=fields
        return d
    added=[k for k in new if k not in old]
    removed=[k for k in old if k not in new]
    revised={}
    moved=[]
    for k,c in new.items():
        if k not in old:continue
        earlier,later=_values(old[k],was),_values(c,now)
        fields=[name for name in earlier if earlier[name]!=later[name]]
        if fields:revised[k]={name:(earlier[name],later[name]) for name in fields}
        if c.get('suggestions') and old[k].get('suggestions'):
            a=earlier['closest match'][0];b=later['closest match'][0]
            if a and b and a!=b:moved.append(dict(source=c['source'],was=a,now=b))
    log=json.loads(json.dumps(log))
    entry=next((e for e in log if e['day']==day),None)
    if entry is None and (added or removed or revised or moved):
        entry=dict(day=day,runs=0,events=[],added=[],changed=[],removed={},removed_keys={},reranked=[],gone=0,more={})
        log.append(entry)
    if entry is not None:
        # The display limit must never cut off same-day reconciliation. Keep only
        # opaque keys and field names for unlisted rows, never their old wording.
        overflow=entry.pop('overflow',{})
        plus={d['key'] for d in entry['added']} | set(overflow.get('added',[]))
        edits={d['key']:d.get('fields',[]) for d in entry['changed']}
        edits.update(overflow.get('changed',{}))
        # Old reports kept counts alone. Mark this day as incomplete rather
        # than guessing which omitted records an incoming change refers to.
        for name in ('added','changed'):
            hidden=entry['more'].get(name,0)-len(overflow.get(name,[]))
            if hidden>0:
                entry['incomplete']=True
                entry['more'][name]=hidden
            else:
                entry['more'].pop(name,None)
        dropped=dict(entry.get('removed_keys') or {});counts=Counter(entry.get('removed') or {})
        baseline=entry.pop('baseline',{})
        for k in added:
            if k in dropped:
                counts[dropped.pop(k)]-=1
                edits[k]=['restored']
            else:plus.add(k)
        for k in removed:
            baseline.pop(k,None)
            if k in plus:plus.remove(k)
            else:
                edits.pop(k,None);counts[old[k]['kind']]+=1
                dropped[k]=old[k]['kind']
        for k,fields in revised.items():
            if k in plus:continue
            # A correction reverted later that day is no longer a net edit.
            initial=baseline.setdefault(k,{})
            changed=edits.setdefault(k,[])
            for name,(former,current) in fields.items():
                if name not in changed:
                    initial[name]=_digest(former)
                    changed.append(name)
                if name in initial and initial[name]==_digest(current):
                    changed.remove(name)
                    del initial[name]
            if not initial:del baseline[k]
            if not changed:del edits[k]
        if baseline:entry['baseline']=baseline
        latest={m['source']:m for m in entry.get('reranked',[])}
        for m in moved:
            source=m['source']
            if source in latest:m['was']=latest[source]['was']
            if m['was']==m['now']:latest.pop(source,None)
            else:latest[source]=m
        entry.update(added=[describe(k) for k in plus if k in new],
                     changed=[describe(k,v) for k,v in edits.items() if k in new],
                     removed={k:v for k,v in sorted(counts.items()) if v>0},
                     removed_keys=dropped,reranked=list(latest.values()),runs=entry.get('runs',0)+1,last=at,
                     events=uniq(entry.get('events',[])+[event]),totals=dict(sorted(Counter(c['kind'] for c in after).items())))
    sources=set(now.values())
    for e in log:
        if e is not entry:
            for field in ('removed_keys','baseline','overflow'):e.pop(field,None)
        for name in ('added','changed'):
            kept=[]
            for d in e.get(name,[]):
                c=new.get(d.get('key'))
                if c:
                    d.update(id=c['id'],title=scrub(c['title'] or c.get('name',''),120),source=c['source'],line=c['line'])
                    kept.append(d)
                else:e['gone']=e.get('gone',0)+1
            kept.sort(key=lambda d:(d['kind'],d['source'],d['line'],d['key']))
            if len(kept)>LOG_ITEMS:
                extra=kept[LOG_ITEMS:]
                e.setdefault('more',{})[name]=e.get('more',{}).get(name,0)+len(extra)
                if e is entry:
                    e.setdefault('overflow',{})[name]=([d['key'] for d in extra] if name=='added' else
                                                       {d['key']:d['fields'] for d in extra})
                kept=kept[:LOG_ITEMS]
            e[name]=kept
        e['reranked']=[m for m in e.get('reranked',[]) if {m.get('source'),m.get('was'),m.get('now')}<=sources]
    log.sort(key=lambda e:e['day'],reverse=True)
    return log[:LOG_DAYS]


def daily(log,day=None,since=None):
    """Readable view of the change log, newest day first. Internal keys are left out."""
    for value in (day,since):
        if value:date.fromisoformat(value)
    view=[]
    for e in log:
        if (day and e['day']!=day) or (since and e['day']<since):continue
        item={k:e.get(k) for k in ('day','runs','last','events','totals')}
        for name in ('added','changed'):
            item[name]=[{k:v for k,v in d.items() if k!='key'} for d in e.get(name,[])]
        item.update(removed=e.get('removed',{}),reranked=e.get('reranked',[]),no_longer_listed=e.get('gone',0),not_listed=e.get('more',{}))
        if e.get('incomplete'):item['incomplete']=True
        view.append(item)
    return view


ISSUE_KEY=re.compile(r'[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*')
CITATION=re.compile(r'(.+?)\s*(?:[:#]\s*(?:L|line\s*)?|,?\s+line\s*)(\d+)(?:\s*\(([\d-]+)\))?',re.I)


def _jira_base(value):
    """Accept a user-supplied, approved HTTPS starting point. Never contact it."""
    if not isinstance(value,str) or len(value)>500 or not re.fullmatch(
            r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*/?',value):
        raise ValueError('Use the approved HTTPS Jira base URL, with optional context path.')
    parsed=urlsplit(value)
    if (not parsed.hostname or parsed.port==0
            or any(part in ('.','..') for part in parsed.path.split('/'))
            or any(not label or label.startswith('-') or label.endswith('-')
                   for label in parsed.hostname.split('.'))):
        raise ValueError('Invalid Jira hostname, port or context path.')
    return value.rstrip('/')


def _same_claim(c,raw):
    """Compare complete wording, including the source field. A fragment is insufficient."""
    current=' '.join(raw.split())
    stored=' '.join(c['summary'].split())
    if (not stored or SKIP.search(raw) or current!=scrub(raw,500)
            or '[address omitted]' in stored or '[number omitted]' in stored):
        return False
    if c['basis']=='reported':
        field=ATTR.fullmatch(current)
        label=c['title'].rpartition(' · ')[2]
        return bool(field and field[1].casefold()==label.casefold() and field[2]==stored)
    if c['basis']=='declared':
        if c['title']=='Database reference':
            db=DB.fullmatch(current)
            return bool(db and db[1]==stored)
        if c['title']=='Table reference':
            table=re.fullmatch(r'(?:tables?(?: names?)?|表名|表名称|数据表(?:名)?|库表(?:名)?)\s*[:：=]\s*(.+)',current,re.I)
            return bool(table and table[1]==stored)
    return current==stored


def _original(c,root,context,jira_base=None):
    if c['part']!='file':
        if c['part']!='Jira issue' or not ISSUE_KEY.fullmatch(c['source']):
            return dict(status='unavailable',note='No valid Jira issue reference.')
        result=dict(status='in Jira',note='Open '+c['source']+' in Jira. The live issue was not checked. Line numbers refer to the synced text.')
        if jira_base:
            result['url']=jira_base+'/browse/'+c['source']
        return result
    if not root:
        return dict(status='not checked',note='Pass --root with the approved source folder to read the original lines.')
    root=root.resolve();f=root/c['source']
    if root not in f.resolve().parents or f.is_symlink() or not f.is_file():
        return dict(status='unavailable',note='The original file is not in that folder.')
    line=c['line'];first=max(1,line-context)
    try:
        raw=read_text_source(f,('.txt','.sql','.md')).splitlines()
        if line<1 or line>len(raw):raise ValueError('Line out of range.')
        lines=_display_lines(raw,first,min(80,line-first+context+1))
    except ValueError as exc:
        return dict(status='changed',note='Evidence changed. '+str(exc))
    if c['kind']=='query':
        return dict(status='located',note='SQL is stored as a template. Compare it with the statement that starts on this line.',lines=lines)
    if _same_claim(c,raw[line-1]):
        return dict(status='verified',note='The full stored wording matches this line. Review its scope and currency separately.',lines=lines)
    return dict(status='differs',note='No complete wording match. Check for an edit, redaction, truncated text or a reviewer summary.',lines=lines)


def locate(cards,reference,root=None,context=2,limit=3,jira_base=None):
    """Resolve exact references first. Only free-text questions use relevance search."""
    if jira_base is not None:jira_base=_jira_base(jira_base)
    reference=reference.strip()
    hits=[c for c in cards if c['id']==reference.lower()]
    spot=CITATION.fullmatch(reference)
    issue=re.fullmatch(r'([A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*)(?:\s*\(([\d-]+)\))?',reference,re.I)
    if not hits and spot:
        # A plausible nearby line is not evidence for the requested citation.
        want=spot[1].strip().casefold();n=int(spot[2])
        same=[c for c in cards if c['source'].casefold()==want]
        if not same:
            same=[c for c in cards if c['source'].casefold().rpartition('/')[2]==want]
        if len({c['source'] for c in same})>1:
            raise ValueError('Ambiguous source filename. Use the full relative path or record ID.')
        hits=[c for c in same if c['line']==n and (not spot[3] or spot[3]==c['date'])]
    elif not hits and issue:
        hits=[c for c in cards if c['source']==issue[1].upper() and (not issue[2] or issue[2]==c['date'])]
        if not hits and not issue[2]:
            hits=[c for c in cards if issue[1].upper() in c['tickets']]
        hits.sort(key=lambda c:c['line'])
    elif not hits and not re.fullmatch('[a-fA-F0-9]{14}',reference):
        hits=search(cards,reference,limit)
    found=[]
    for c in hits[:limit]:
        cite=c['source']+(', line '+str(c['line']) if c['line'] else '')+(' ('+c['date']+')' if c['date'] else '')
        found.append(dict(record=c['id'],title=c['title'],kind=c['kind'],basis=c['basis'],date=c['date'],tickets=c['tickets'],
                          source=c['source'],part=c['part'],line=c['line'],cite=cite,stored=c['summary'],
                          original=_original(c,root,context,jira_base)))
    return found


def main():
    p=argparse.ArgumentParser(description=__doc__)
    cmd=p.add_subparsers(dest='command',required=True)
    build=cmd.add_parser('build')
    build.add_argument('inputs',type=Path)
    build.add_argument('output',type=Path)
    build.add_argument('--annotations',type=Path)
    build.add_argument('--extend',type=Path,help='Merge a new batch with a previous trusted index and write a new HTML file.')
    skim=cmd.add_parser('candidates')
    skim.add_argument('source',type=Path)
    skim.add_argument('--offset',type=int,default=0)
    read=cmd.add_parser('excerpt')
    read.add_argument('source',type=Path)
    read.add_argument('part')
    read.add_argument('start',type=int)
    read.add_argument('--count',type=int,default=5)
    build.add_argument('--replace',action='store_true')
    build.add_argument('--today',help='Day to file this edition under in the change log, as YYYY-MM-DD. Defaults to today.')
    history=cmd.add_parser('changes')
    history.add_argument('index',type=Path)
    history.add_argument('--day',help='One day, as YYYY-MM-DD.')
    history.add_argument('--since',help='That day and later, as YYYY-MM-DD.')
    origin=cmd.add_parser('source')
    origin.add_argument('index',type=Path)
    origin.add_argument('reference',help='A record ID, a source and line such as OPS-104-cost.txt:5, or a question.')
    origin.add_argument('--root',type=Path,help='Approved source folder, to read the original lines.')
    origin.add_argument('--jira-base',help='Approved Jira HTTPS base to link synced issues. No network request or saved setting.')
    origin.add_argument('--context',type=int,default=2,choices=range(0,11))
    origin.add_argument('--limit',type=int,default=3,choices=range(1,11))
    for name in ('search','review'):
        rank=cmd.add_parser(name)
        rank.add_argument('index',type=Path)
        rank.add_argument('question')
        rank.add_argument('--limit',type=int,default=5,choices=range(1,21))
    a=p.parse_args()
    try:
        if a.command=='build':
            cards,report=compile_cards(a.inputs,a.annotations)
            earlier=[];log=[];newest=max((c['date'] for c in cards),default='')
            if a.replace and not a.extend and a.output.is_file() and not a.output.is_symlink():
                earlier=load_index(a.output);log=load_changes(a.output)
            if a.extend:
                if a.extend.resolve()==a.output.resolve():raise ValueError('Keep the prior index and choose a new file for the merged edition.')
                prior=load_index(a.extend)
                earlier=json.loads(json.dumps(prior));log=load_changes(a.extend)
                existing=defaultdict(set)
                for c in prior:existing[c['source']].add(c['id'])
                for c in cards:
                    if c['source'] in existing and c['id'] not in existing[c['source']]:
                        raise ValueError('Source name reused for a different record. Rebuild from the collection or supply a distinct batch folder.')
                cards=arrange(prior+cards)
                report['merged_totals']=dict(Counter(c['kind'] for c in cards))
            # Bundled fictional batches only. The second batch extends the first to show a later day.
            demo=not a.annotations and (a.inputs.resolve()==(REF/'knowledge-sample').resolve() and not a.extend
                or a.inputs.resolve()==(REF/'knowledge-update').resolve() and bool(a.extend) and SAMPLE_TITLE in a.extend.read_text(encoding='utf-8'))
            # A demo is dated by its newest fictional record, so that it rebuilds byte for byte.
            day=a.today or (newest if demo and newest else date.today().isoformat())
            at=day+'T00:00:00Z' if demo or a.today else datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
            log=track(earlier,log,cards,day,at,'extend' if a.extend else 'rebuild' if earlier else 'build')
            write_index(cards,a.output,a.replace,demo,changes=log)
            today=next((e for e in log if e['day']==day),None)
            if today:report['change_log']=dict(day=day,added=_total(today,'added'),changed=_total(today,'changed'),removed=sum(today['removed'].values()))
            print(json.dumps(report))
        elif a.command=='candidates':
            if a.offset<0:raise ValueError('Use a non-negative offset.')
            suggestions=list(candidates(a.source))
            print(json.dumps(dict(total=len(suggestions),review=suggestions[a.offset:a.offset+40]),ensure_ascii=False,indent=2))
        elif a.command=='excerpt':
            print(json.dumps(excerpt(a.source,a.part,a.start,a.count),ensure_ascii=False,indent=2))
        elif a.command=='changes':
            load_index(a.index)
            print(json.dumps(daily(load_changes(a.index),a.day,a.since),ensure_ascii=False,indent=2))
        elif a.command=='source':
            if a.root and not a.root.is_dir():raise ValueError('Supply the approved source folder.')
            print(json.dumps(locate(load_index(a.index),a.reference,a.root,a.context,a.limit,a.jira_base),ensure_ascii=False,indent=2))
        else:
            cards=load_index(a.index)
            hits=search(cards,a.question,a.limit)
            if a.command=='review':
                sig=' '.join(a.question.split()).casefold()
                exact=[c for c in cards if sig and sig==' '.join(c['summary'].split()).casefold()]
                hits=(exact+[c for c in hits if c not in exact])[:a.limit]
                hits=dict(outcome='duplicate wording' if exact else 'compare before merging' if hits else 'new topic or vocabulary gap',
                          suggested_section=(exact or hits)[0]['path'] if hits else None,
                          candidates=hits,verify=['scope','exceptions','verification','source','current owner','effective date'])
            print(json.dumps(hits,ensure_ascii=False,indent=2))
    except (ValueError,OSError,csv.Error,KeyError,TypeError) as exc:
        p.error(str(exc))


if __name__=='__main__':main()
