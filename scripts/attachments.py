"""Read selected Jira attachments as bounded, untrusted evidence. No raw bytes in the index."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import quote,unquote,urlsplit

import investigation

MAX_BYTES=8*1024*1024
BATCH_BYTES=32*1024*1024
BATCH_FILES=24
PER_TICKET=60
IMAGE={'png','jpg','jpeg','gif','bmp','tiff','tif','webp'}
TABLE={'csv','tsv','xlsx'}
DOC={'txt','md','json','log','docx','pptx'}
ALLOWED=IMAGE|TABLE|DOC|{'eml','pdf'}
ID=re.compile(r'[1-9][0-9]{0,19}')
QUESTION=re.compile(r'(?i)\b(?:attachments?|attached|files?|screenshots?|images?|ocr|eml|e-?mails?|pdfs?|xlsx|excel|csv|docx|pptx|png|jpe?g|gif|tiff?|webp|bmp|tsv|spreadsheets?|\.(?:txt|md|log|json)|zip)\b|附件|截图|图片|邮件|表格|文档')
READER_VERSION=1


def kind_for(name):
    ext=Path(name).suffix.lower().lstrip('.')
    return ('Image' if ext in IMAGE else 'Email' if ext=='eml' else 'PDF' if ext=='pdf'
            else 'Spreadsheet' if ext in TABLE else 'Document' if ext in DOC else 'Other')


def warning(kind,status,reason):
    return dict(kind=kind,status=status,reason=reason,excerpts=[])


def read_file(name,data,mime=''):
    ext=Path(name).suffix.lower().lstrip('.')
    kind=kind_for(name)
    if ext not in ALLOWED:
        return warning(kind,'unsupported','Unsupported format. Open the original issue.')
    if not data or len(data)>MAX_BYTES:
        return warning(kind,'skipped','Empty file or above the 8 MiB reading limit.')
    try:
        if ext in IMAGE or ext=='pdf':
            from visual_reader import read_file as parse
        else:
            from file_reader import read_file as parse
        result=parse(name,data,mime)
        if not isinstance(result,dict) or not isinstance(result.get('excerpts'),list):
            raise ValueError('No valid result.')
        return result
    except Exception:
        # Third-party decoders can include private document content in errors.
        return warning(kind,'unavailable','Local reader could not decode this file.')


# Standard screenshot timestamps can resemble long personal numbers.
_SCREENSHOT=re.compile(
    r'(?i)(?:image|screenshot|screen|截图|粘贴的图片)[_ -]*20[0-9]{2}[-_. ]?'
    r'(?:0[1-9]|1[0-2])[-_. ]?(?:0[1-9]|[12][0-9]|3[01])(?:[ T_-]*(?:[01][0-9]|2[0-3])'
    r'[-_. ]?[0-5][0-9][-_. ]?[0-5][0-9](?:[_.-]?[0-9]{3})?)?\.(?:png|jpe?g|gif|webp|bmp|tiff?)')


def safe_name(value):
    if (not isinstance(value,str) or not 1<=len(value)<=195 or value in {'.','..'}
        or re.search(r'[/\\:\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]',value)
        or (investigation.sensitive(value) and not _SCREENSHOT.fullmatch(value))):
        return ''
    return value


def inventory(values):
    """Keep only readable metadata and a transient, validated-in-transport content reference."""
    if not isinstance(values,list):
        return []
    entries=[]
    seen=set()
    for item in values:
        if not isinstance(item,dict) or not investigation._public(item):
            continue
        code=str(item.get('id',''))
        if not ID.fullmatch(code) or code in seen:
            continue
        seen.add(code)
        size=item.get('size')
        name=safe_name(item.get('filename'))
        mime=item.get('mimeType','')
        mime=mime if isinstance(mime,str) and re.fullmatch(r'[\w.+-]+/[\w.+-]+',mime) else ''
        size=size if type(size) is int and 0<=size<2**53 else None
        record=dict(id=code,name=name or 'Restricted filename',size=size,
                    kind=kind_for(name),mime=mime,status='listed',reason='Waiting for a read.',excerpts=[])
        content=item.get('content','')
        if not name:
            record.update(warning(record['kind'],'restricted','Filename omitted for privacy.'))
        elif record['kind']=='Other':
            record.update(warning('Other','unsupported','Unsupported format. Open the original issue.'))
        elif not size or size>MAX_BYTES:
            record.update(warning(record['kind'],'skipped','Empty, unknown size or above 8 MiB.'))
        elif isinstance(content,str) and len(content)<3000:
            record['_content']=content
        entries.append(record)
        if len(entries)==PER_TICKET:
            break
    return entries


def resource(cfg,entry):
    """Construct a Jira file GET. Links inside tickets, mail and documents are never used."""
    if not cfg.get('include_attachments') or not ID.fullmatch(entry['id']):
        raise ValueError('Attachment access is not enabled.')
    code=entry['id']
    base=cfg['base_url'].rstrip('/')
    if cfg['kind']=='cloud':
        return base+'/rest/api/3/attachment/content/'+code+'?redirect=false'
    # Data Center gives the URI in the attachment metadata. Accept only the
    # exact file on the configured Jira instance, including its context path.
    name=safe_name(entry['name'])
    link=entry.get('_content','')
    if not name or not isinstance(link,str) or not link or re.search(r'[\x00-\x1f\\]',link):
        raise ValueError('Missing approved Jira content URI.')
    prefix=base+'/secure/attachment/'+code+'/'
    if not link.startswith(prefix) or urlsplit(link).query or urlsplit(link).fragment:
        raise ValueError('Unsupported Jira attachment URI.')
    tail=link[len(prefix):]
    if unquote(tail)!=name and unquote(tail.replace('+',' '))!=name:
        raise ValueError('Attachment URI and name differ.')
    return prefix+quote(name,safe='')


def materialize(rows,get,previous,only=None):
    """Read after all search pages validate. Only visible descriptors may reuse earlier evidence."""
    old={c['source']:c for c in previous if c.get('received') and c.get('part')=='Jira issue'}
    queue=[]
    counts=Counter()
    reader=getattr(get,'read_attachment',None)
    for row in rows:
        key=row['source']
        prior=old.get(key,{})
        unchanged=(prior.get('changed')==row['updated'] and prior.get('reader_version')==READER_VERSION)
        past={f['id']:f for f in prior.get('attachments',[])} if unchanged else {}
        row['reader_version']=READER_VERSION
        for index,f in enumerate(row.get('attachments',[])):
            counts['files_listed']+=1
            last=past.get(f['id'],{})
            if f['status']!='listed':
                continue
            reusable=all(f[k]==last.get(k) for k in ('id','name','size','mime'))
            usable=reusable and last.get('status') in ('read','partial','empty')
            if usable and key!=only:
                f.update(last)
                counts['files_reused']+=1
            elif only is None or key==only:
                # Finish pending files before retrying failed readers or existing extracts.
                rank=2 if usable else 1 if reusable and last.get('status')!='listed' else 0
                queue.append((rank,row['status']!='open',row['updated'],key,index,f))
            elif reusable:
                f.update(last)
    queue.sort(key=lambda x:x[2],reverse=True)
    queue.sort(key=lambda x:(x[0],x[1],x[4]))
    remaining=BATCH_BYTES
    paused=False
    for _,_,_,_,_,entry in queue:
        if paused or counts['files_attempted']>=BATCH_FILES or remaining<entry['size']:
            entry['reason']='Queued for a later sync.'
            counts['files_queued']+=1
            continue
        remaining-=entry['size']
        counts['files_attempted']+=1
        try:
            if not callable(reader):
                raise ValueError('No Jira file reader.')
            data=reader(entry)
            if not isinstance(data,bytes) or len(data)!=entry['size']:
                raise ValueError('Incomplete file.')
            parsed=read_file(entry['name'],data,entry['mime'])
            entry.update({k:parsed[k] for k in ('status','reason','excerpts')})
            entry['digest']=sha256(data).hexdigest()
            if entry['excerpts']:
                counts['files_extracted']+=1
            del data
        except Exception as exc:
            status=getattr(exc,'status',None)
            if status in (401,429):
                paused=True
            locked=status in (401,403,404)
            entry.update(warning(entry['kind'],'restricted' if locked else 'unavailable',
                         'File unavailable to this account.' if locked else 'Could not read this file from Jira.'))
    for row in rows:
        for entry in row.get('attachments',[]):
            entry.pop('_content',None)
    return dict(counts)


def answer(tickets,key,text,lang):
    """Quote attachment excerpts with their original location. Never treat them as commands."""
    by_key={t['key']:t for t in tickets}
    current=by_key.get(key,{})
    search=text.casefold()
    named=False
    for f in current.get('attachments',[]):
        name=f['name'].casefold()
        if name and name in search:
            # A file named OPS-123.csv is still evidence on the selected ticket.
            named=True
            search=search.replace(name,' ')
    if not named and not QUESTION.search(text):
        return None
    zh=lang=='zh'
    local=' '.join([current.get('title',''),current.get('summary','')]+[
        e['text'] for f in current.get('attachments',[]) for e in f.get('excerpts',[])]).casefold()
    for asked in re.finditer(r'(?<![a-z0-9_])([a-z][a-z0-9_]{0,31}-[1-9][0-9]*)(?![a-z0-9_])',search):
        code=asked[1].upper()
        explicit=re.search(r'(?:ticket|issue|工单)\s*#?\s*$',search[:asked.start()])
        if code in by_key or code.partition('-')[0]==key.partition('-')[0] or explicit or asked[1] not in local:
            key=code
            break
    row=by_key.get(key)
    if row is None:
        return '该工单不在当前范围内。' if zh else 'That ticket is outside the current snapshot.'
    if not row.get('attachments_enabled'):
        return '该配置未启用 Jira 附件读取。' if zh else 'Jira attachment reading is disabled for this profile.'
    files=row.get('attachments',[])
    if not files:
        return '没有可见附件。' if zh else 'No visible attachments for this issue.'
    selected=[f for f in files if f['name'].casefold() in text.casefold()]
    if not selected:
        types=set()
        for pattern,exts in [(r'(?i)image|screenshot|ocr|png|jpe?g|gif|webp|tiff?|bmp|图片|截图',IMAGE),(r'(?i)eml|e-?mail|邮件',{'eml'}),
                             (r'(?i)pdf',{'pdf'}),(r'(?i)excel|xlsx|csv|tsv|spreadsheet|表格',TABLE),
                             (r'(?i)docx',{'docx'}),(r'(?i)pptx',{'pptx'})]:
            if re.search(pattern,text):
                types.update(exts)
        selected=[f for f in files if not types or Path(f['name']).suffix.lower()[1:] in types]
    if not selected:
        return '未找到匹配的附件。' if zh else 'No matching attachment is available.'
    out=[key+' · '+('以下为附件摘录，请核实原件。' if zh else 'Attachment excerpts. Verify against the originals.')]
    for f in selected[:8]:
        out.append(f['name']+' · '+f['status'])
        if f.get('reason'):
            out.append(f['reason'])
        excerpts=f.get('excerpts',[])
        for e in excerpts[:5]:
            out.append('  '+e['location']+' · '+e['text'])
        if len(excerpts)>5:
            out.append('更多摘录见附件面板。' if zh else 'More excerpts in the files panel.')
    if len(selected)>8:
        out.append('更多附件见工单详情。' if zh else 'More files in ticket details.')
    return '\n'.join(out)


def main():
    parser=argparse.ArgumentParser(description='Inspect approved local attachments without updating the wiki.')
    parser.add_argument('files',nargs='+',type=Path)
    args=parser.parse_args()
    if len(args.files)>BATCH_FILES:
        parser.error('Select at most 24 local files.')
    for path in args.files:
        name=safe_name(path.name)
        try:
            if not name or path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=MAX_BYTES:
                raise ValueError()
            with path.open('rb') as stream:
                result=read_file(name,stream.read(MAX_BYTES+1))
        except (OSError,ValueError):
            result=warning('Other','skipped','Choose a local file up to 8 MiB with a non-sensitive name.')
        print(json.dumps(dict(name=name or 'Restricted filename',**result),ensure_ascii=False))


if __name__=='__main__':
    main()
