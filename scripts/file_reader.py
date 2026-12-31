"""Local, bounded attachment excerpts. No persistence, network, macros or formula evaluation."""
import codecs
import csv
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from html.parser import HTMLParser
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
import zlib

import investigation

MAX_BYTES = 8 * 1024 * 1024
_MAX_LINES = 4000
_MAX_TEXT = 4000
_MAX_EXCERPTS = 40
_FORMATS = {
    'txt': 'text/plain', 'md': 'text/markdown', 'log': 'text/x-log',
    'csv': 'text/csv', 'tsv': 'text/tab-separated-values', 'json': 'application/json',
    'eml': 'message/rfc822',
    'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
}
_SENSITIVE = re.compile(
    r'(?i)\b(?:mailto|data|file|javascript|cid|tel):|\b(?:www\.|[A-Za-z0-9.-]{1,255}\.(?:com|net|org|io|cn)\b)|'
    r'\bwith\s+\w+\s+as\b|'
    r'\b(?:authorization|sessionid|cookie|passwd|pwd|passphrase|client[_ -]?id|ssh|oauth|username)\b|'
    r'\b(?:access|signing|encryption)[ _-]?key\b|(?:^|\s)(?:key|user)\s*[:=]|'
    r'\b(?:sql|select|insert into|delete from|create table|alter table|drop table|merge into|'
    r'update\s+\S+\s+set|truncate table|exec(?:ute)?|union all|grant|revoke)\b|'
    r'^\s*(?:where|join|from|group by|order by|having)\b|'
    r'<[/!?a-z][^>]*>|\[[^\]]*\]\(|[\\]{2}|[a-z]:[\\/]|(?:/home/|/users/)|'
    r'登录名|用户名|身份证|银行卡|联系方式|AccessKeyId')
_HEADER = re.compile(r'(?i)^(?:to|subject|from|bcc|cc|reply-to|return-path|sent|date|message-id|'
                     r'x-[\w-]+|发件人|收件人|抄送|主题|发送时间)\s*[:：]')
_FORMULA = re.compile(r'^(?:[=@]|[+-](?!\d+(?:\.\d+)?$))')
_SECRET_FIELD = re.compile(r'(?i)(?:password|passcode|passwd|pwd|api[_ -]?key|token|secret|credential|bearer|'
                           r'authentication|authorization|cookie|sessionid|private[_ -]?key|密码|密钥|口令)')


class _Restricted(Exception):
    pass


class _Limit(Exception):
    pass


def _result(kind, status, reason, excerpts=None):
    return dict(kind=kind, status=status, reason=reason, excerpts=excerpts or [])


def _normal(value):
    return ' '.join(value.split())


def _unsafe(value):
    # Normalize for detection only. Keep the source spelling in the returned excerpt.
    value = unicodedata.normalize('NFKC', value)
    return (investigation.sensitive(value) or _SENSITIVE.search(value) or _SECRET_FIELD.search(value) or _HEADER.match(value)
            or _FORMULA.match(value) or any(unicodedata.category(ch) in ('Cc','Cf','Cs') for ch in value))


def pack(kind, pairs, partial=False):
    """Shared privacy and size gate for document, PDF and OCR line readers."""
    excerpts, length, hidden, scanned = [], 0, False, 0
    block = None
    for i, (location, text) in enumerate(pairs):
        if i >= _MAX_LINES:
            partial = True
            break
        if not isinstance(text, str) or not isinstance(location, str) or len(text) > 4096 or len(location) > 80:
            partial = True
            continue
        scanned += len(text)
        if scanned > 512 * 1024:
            partial = True
            break
        location, text = _normal(location), _normal(text)
        if block:
            if ((block == 'key' and '-----END' in text) or
                    (block == 'sql' and (';' in text or not text)) or block == 'next'):
                block = None
            hidden = True
            continue
        if not text:
            continue
        if len(excerpts) >= _MAX_EXCERPTS or length >= _MAX_TEXT:
            partial = True
            break
        if not location or _unsafe(location) or _unsafe(text):
            hidden = True
            if '-----BEGIN' in text:
                block = 'key'
            elif re.match(r'(?i)^\s*(select|insert into|delete from|update\s+\S+\s+set|with\s+\w+\s+as)\b', text) and ';' not in text:
                block = 'sql'
            elif _SECRET_FIELD.fullmatch(text) or _SECRET_FIELD.search(text) and text.endswith((':','：','=')):
                block = 'next'
            continue
        room = min(420, _MAX_TEXT - length)
        if len(text) > room:
            partial = True
            if room < 20:
                break
            text = text[:room-1].rstrip() + '…'
        excerpts.append(dict(location=location, text=text))
        length += len(text)
    if not excerpts and hidden:
        return _result(kind, 'restricted', 'No shareable excerpts after filtering.')
    if partial or hidden:
        return _result(kind, 'partial', 'Some content was omitted for privacy or size.', excerpts)
    if not excerpts:
        return _result(kind, 'empty', 'No readable body text.')
    return _result(kind, 'read', 'Selected local excerpts.', excerpts)


def _decode(data, charset=''):
    if not charset:
        charset = 'utf-16' if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else 'utf-8-sig'
    if len(charset) > 40 or not re.fullmatch(r'[a-zA-Z0-9_ .-]+', charset):
        raise ValueError
    encoding = codecs.lookup(charset).name
    if encoding not in {'utf-8','utf-8-sig','ascii','utf-16','utf-16-le','utf-16-be','iso8859-1',
                        'cp1252','gb18030','gbk','gb2312','big5','shift_jis'}:
        raise ValueError
    text = data.decode(encoding)
    if '\x00' in text:
        raise ValueError
    return text


def _lines(text, label='Line'):
    for n, line in enumerate(io.StringIO(text, newline=None),1):
        yield f'{label} {n}', line


def _scrub_row(cells, hidden):
    """Do not disclose an adjacent value or a later value in a sensitive column."""
    protected = [k for k,s in cells if _SECRET_FIELD.search(unicodedata.normalize('NFKC',s))]
    if protected:
        hidden.update(protected)
        return []
    return [(k, s) for k, s in cells if k not in hidden and s and not _unsafe(_normal(s))]


def _table(kind, text):
    rows = csv.reader(io.StringIO(text, newline=''), delimiter=',' if kind == 'csv' else '\t', strict=True)
    omitted, pairs, hidden = False, [], set()
    for n, row in enumerate(rows, 1):
        if n > _MAX_LINES or len(pairs) > _MAX_EXCERPTS:
            omitted = True
            break
        if len(row) > 128 or any(len(s) > 4096 for s in row):
            omitted = True
            continue
        whole = [(i, s.strip()) for i, s in enumerate(row) if s.strip()]
        usable = _scrub_row(whole, hidden)
        omitted |= len(usable) < len(whole)
        if usable:
            pairs.append((f'Row {n}', ' | '.join(f'C{i+1}: {s}' for i, s in usable)))
    return pack(kind, pairs, omitted)


def _json_items(data):
    if len(data) > 512 * 1024 or sum(data.count(c) for c in '{}[],:') > 30000:
        raise _Limit
    pending = [('JSON $', json.loads(data))]
    while pending:
        path, value = pending.pop()
        if len(path) > 80 or _unsafe(path) or re.search(r'(?i)\.(?:headers?|email|phone|addresses?)(?:\.|$)',path):
            yield 'JSON', '[private value]'
        elif isinstance(value, dict):
            pending.extend((path + '.' + k, v) for k, v in reversed(list(value.items())))
        elif isinstance(value, list):
            pending.extend((f'{path}[{i}]', v) for i, v in reversed(list(enumerate(value))))
        elif value is not None:
            yield path, str(value)


_END = re.compile(
    r'(?i)^(?:>|--(?:\s|$)|[-_ ]{3,}|on .+ wrote\s*:|begin forwarded message|forwarded message|'
    r'original message|(?:from|sent|发件人|发送时间)\s*[:：]|.+写道[：:]|'
    r'(?:best(?: regards| wishes)?|kind regards|warm regards|regards|thanks(?: and regards)?|'
    r'thank you|sincerely|cheers|many thanks|sent from my|此致|敬礼|谢谢|感谢|发自我的)(?:$|[\s,!，。！]))')
_GREET = re.compile(r'(?i)^(?:hello|dear|hi|hey|你好|您好)(?:[\s,!，。！]|$)')
_BLOCK = {'head','title','script','style','noscript','iframe','frame','object','svg','math','form','template',
          'video','audio','canvas','a','button'}
_VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
_BREAKS = {'div','p','br','section','article','tr','li','h1','h2','h3','h4','h5','h6','pre'}


class _BodyHTML(HTMLParser):
    """Keep visible text only. A mail quote or signature ends the current message."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignored = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if self.ignored:
            if tag not in _VOID:
                self.ignored.append(tag)
            return
        fields = dict(attrs)
        marker = ' '.join(str(fields.get(k,'')) for k in ('id','class','data-marker')).lower()
        style = re.sub(r'\s+', '', str(fields.get('style','')).lower())
        if tag in ('blockquote','hr') or re.search('signature|gmail_quote|yahoo_quoted|divrplyfwdmsg|moz-cite|reply-header|appendonsend',marker):
            self.done = True
        elif tag in _BLOCK or 'hidden' in fields or 'display:none' in style or 'visibility:hidden' in style:
            if tag not in _VOID:
                self.ignored.append(tag)
        elif tag in _BREAKS:
            self.parts.append('\n')
        elif tag in ('th','td'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
        elif tag in _BREAKS:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.ignored and not self.done:
            self.parts.append(data)


def _body_part(message, depth=0):
    if depth > 12:
        raise _Limit
    if message.get_content_disposition() not in ('inline', None) or message.get_filename() is not None:
        return None
    kind = message.get_content_type()
    if kind in ('text/plain','text/html'):
        return message
    if kind not in ('multipart/alternative','multipart/mixed','multipart/related','multipart/signed'):
        return None
    fallback = None
    for part in message.iter_parts():
        body = _body_part(part,depth+1)
        if body is not None:
            if kind != 'multipart/alternative' or body.get_content_type() == 'text/plain':
                return body
            fallback = body
        if kind in ('multipart/related','multipart/signed'):
            break
    return fallback


def _mail(data):
    if (data.count(b'\n') > 140000 or len(re.findall(br'(?m)^--',data)) > 256 or
            len(re.findall(br'(?im)^content-type\s*:',data)) > 80):
        raise _Limit
    # Limit header work before the MIME parser sees untrusted markup.
    if not re.search(br'\r?\n\r?\n',data[:65536]):
        raise ValueError
    message = BytesParser(policy=policy.default).parsebytes(data)
    body = _body_part(message)
    if body is None:
        return _result('eml','empty','No supported message body.')
    payload = body.get_payload(decode=True)
    if not isinstance(payload,bytes) or len(payload) > 1024 * 1024:
        raise _Limit
    text = _decode(payload, body.get_content_charset() or '')
    label = 'Body line'
    if body.get_content_type() == 'text/html' or re.search(r'(?i)<(?:html|script|iframe|style|body|div)\b',text):
        if len(text) > 256 * 1024 or text.count('<') > 10000:
            raise _Limit
        parser = _BodyHTML()
        parser.feed(text)
        parser.close()
        text = ''.join(parser.parts)
        label = 'HTML body line'

    def visible():
        for loc, line in _lines(text, label):
            if len(line) > 4096:
                yield loc, line
                continue
            line = _normal(line)
            normalized = unicodedata.normalize('NFKC',line)
            if _END.match(normalized):
                break
            if line and not (_HEADER.match(normalized) or _GREET.match(normalized)):
                yield loc, line
    return pack('eml',visible())


def _tag(el):
    return el.tag.rsplit('}',1)[-1]


def _attr(el, name, default=''):
    return next((v for k,v in el.attrib.items() if k.rsplit('}',1)[-1] == name), default)


def _member(archive, path):
    with archive.open(path) as stream:
        return stream.read(archive.getinfo(path).file_size + 1)


def _xml(archive, path):
    raw = _member(archive,path)
    if b'\0' in raw or re.search(br'(?i)<!(?:DOCTYPE|ENTITY)',raw):
        raise _Restricted
    if raw.count(b'<') > 80000:
        raise _Limit
    root = ET.fromstring(raw.decode('utf-8-sig'))
    stack = [(root,0)]
    while stack:
        node, depth = stack.pop()
        if depth > 64:
            raise _Limit
        stack.extend((c,depth+1) for c in node)
    return root


def _paragraphs(root):
    for node in root:
        if _tag(node) in ('del','moveFrom','fldSimple','object','drawing','hyperlink'):
            continue
        if _tag(node)=='sp' and any(_tag(x)=='cNvPr' and x.get('hidden') in ('1','true') for x in node.iter()):
            continue
        if _tag(node) == 'p':
            yield node
        else:
            yield from _paragraphs(node)


def _docx(archive):
    root = _xml(archive,'word/document.xml')
    page, pairs, omitted, field_depth = 1, [], False, 0
    for n, para in enumerate(_paragraphs(root),1):
        content = []
        if any(_tag(x)=='pageBreakBefore' for x in para.iter()):
            page += 1
        for run in para:
            if _tag(run) != 'r':
                continue
            fields = [_attr(x,'fldCharType') for x in run if _tag(x)=='fldChar']
            if fields:
                field_depth = max(0,field_depth + fields.count('begin') - fields.count('end'))
                omitted = True
                continue
            if field_depth or any(_tag(x) in ('vanish','webHidden','instrText') for x in run.iter()):
                continue
            for node in run:
                tag = _tag(node)
                if tag == 't':
                    content.append(node.text or '')
                elif tag == 'lastRenderedPageBreak' or tag == 'br' and _attr(node,'type')=='page':
                    if content:
                        pairs.append((f'Page {page} · paragraph {n}', ''.join(content)))
                    page += 1
                    content = []
                elif tag in ('br','tab','cr'):
                    content.append(' ')
        if content:
            pairs.append((f'Page {page} · paragraph {n}', ''.join(content)))
        if len(pairs) > _MAX_LINES:
            omitted = True
            break
    return pack('docx', pairs, omitted)


def _parts(archive, kind):
    """Follow only exact local worksheet/slide paths inside the current archive."""
    if kind == 'xlsx':
        folder, stem, main, element = 'xl','worksheets/sheet','workbook.xml','sheet'
    else:
        folder, stem, main, element = 'ppt','slides/slide','presentation.xml','sldId'
    pattern = re.compile(re.escape(folder+'/'+stem) + r'([1-9][0-9]{0,5})\.xml')
    mainpath = folder+'/'+main
    relpath = folder+'/_rels/'+main+'.rels'
    files = {name:int(m[1]) for name in archive.namelist() if (m:=pattern.fullmatch(name))}
    if mainpath not in archive.namelist():
        for name in sorted(files,key=files.get):
            yield files[name], name
        return
    rels = {}
    if relpath in archive.namelist():
        for rel in _xml(archive,relpath):
            target = rel.get('Target','')
            if rel.get('TargetMode','Internal') != 'Internal':
                continue
            local = target[1:] if target.startswith('/') else folder+'/'+target
            if local in files:
                rels[rel.get('Id')] = local
    seen = set()
    for i, node in enumerate((x for x in _xml(archive,mainpath).iter() if _tag(x)==element),1):
        if node.get('state','visible') != 'visible':
            continue
        ref = next((v for k,v in node.attrib.items() if k.endswith('}id')),None)
        path = rels.get(ref) if relpath in archive.namelist() else f'{folder}/{stem}{i}.xml'
        if path in files and path not in seen:
            seen.add(path)
            yield i, path


def _pptx(archive):
    pairs, omitted = [], False
    for i, path in _parts(archive, 'pptx'):
        slide = _xml(archive, path)
        if slide.get('show','1') in ('0','false'):
            omitted = True
            continue
        for n, para in enumerate(_paragraphs(slide),1):
            content = ''.join(x.text or '' for run in para if _tag(run)=='r'
                              and not any(_tag(k) in ('hlinkClick','hlinkMouseOver') for k in run.iter())
                              for x in run if _tag(x)=='t')
            if content:
                pairs.append((f'Slide {i} · paragraph {n}',content))
        if len(pairs)>_MAX_LINES:
            omitted = True
            break
    return pack('pptx',pairs,omitted)


def _rich(el):
    return ''.join(x.text or '' for x in el.iter() if _tag(x)=='t')


def _xlsx(archive):
    shared = []
    if 'xl/sharedStrings.xml' in archive.namelist():
        shared = [_rich(c) for c in _xml(archive,'xl/sharedStrings.xml') if _tag(c)=='si']
    pairs, omitted, budget = [], False, 1024 * 1024
    for i, path in _parts(archive, 'xlsx'):
        sheet = _xml(archive,path)
        hidden = set()
        for col in sheet.iter():
            if _tag(col)=='col' and col.get('hidden') in ('1','true'):
                first, last = int(col.get('min','0')), int(col.get('max','0'))
                if not 1 <= first <= last <= 16384 or len(hidden)+last-first+1>16384:
                    raise _Limit
                hidden.update(range(first,last+1))
        for row in sheet.iter():
            if _tag(row) != 'row':
                continue
            if row.get('hidden') in ('1','true'):
                omitted = True
                continue
            cells, refs = [], {}
            for cell in row:
                if _tag(cell) != 'c':
                    continue
                ref = cell.get('r','')
                m = re.fullmatch(r'([A-Z]{1,3})[1-9]\d{0,6}',ref)
                if not m or any(_tag(node)=='f' for node in cell):
                    omitted = True
                    continue
                col = 0
                for ch in m[1]:
                    col = col * 26 + ord(ch)-64
                if col in hidden:
                    omitted = True
                    continue
                value = next((x.text or '' for x in cell if _tag(x)=='v'),'')
                if cell.get('t')=='s':
                    if not value.isdigit() or int(value) >= len(shared):
                        omitted = True
                        continue
                    value = shared[int(value)]
                elif cell.get('t')=='inlineStr':
                    value = _rich(cell)
                budget -= len(value)
                if budget < 0:
                    return pack('xlsx',pairs,True)
                if value:
                    cells.append((col,value))
                    refs[col] = ref
            usable = _scrub_row(cells,hidden)
            omitted |= len(usable)<len(cells)
            pairs.extend((f'Sheet {i} · {refs[col]}',value) for col,value in usable)
            if len(pairs)>_MAX_LINES:
                return pack('xlsx',pairs,True)
    return pack('xlsx',pairs,omitted)


def _office(kind,data):
    if not data.startswith(b'PK\x03\x04'):
        raise ValueError
    footer = data.rfind(b'PK\x05\x06',-65557)
    if footer < 0 or footer+22 > len(data):
        raise ValueError
    if (int.from_bytes(data[footer+10:footer+12],'little') > 512 or
            int.from_bytes(data[footer+12:footer+16],'little') > 512 * 1024):
        raise _Limit
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = archive.infolist()
        if (len(files)>512 or len({f.filename for f in files})!=len(files)
                or sum(f.file_size for f in files) > 24 * 1024 * 1024):
            raise _Limit
        for info in files:
            path = info.filename.lower()
            if (info.flag_bits & 1 or '..' in path.split('/') or '\\' in path or path.startswith('/')
                    or 'vbaproject' in path or '/activex/' in path or '/macrosheets/' in path):
                raise _Restricted
            if info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
                raise _Restricted
            if path.endswith(('.xml','.rels')) and info.file_size > 3 * 1024 * 1024:
                raise _Limit
        if ('[Content_Types].xml' in archive.namelist()
                and b'macroenabled' in _member(archive,'[Content_Types].xml').lower()):
            raise _Restricted
        return {'docx':_docx,'xlsx':_xlsx,'pptx':_pptx}[kind](archive)


def read_file(name: str, data: bytes, mime: str = '') -> dict:
    """Return minimized excerpts only. Discard raw bytes when this call ends."""
    ext = name.rsplit('.',1)[-1].casefold() if '.' in name else ''
    media = mime.partition(';')[0].lower().strip()
    kind = ext if ext in _FORMATS else None
    if not ext:
        kind = next((k for k, v in _FORMATS.items() if v==media),None)
    if not kind:
        return _result('file','unsupported','This file type is not supported.')
    if not isinstance(data,bytes):
        return _result(kind,'unavailable','Attachment bytes are unavailable.')
    if not data:
        return _result(kind,'empty','The attachment is empty.')
    try:
        if len(data)>MAX_BYTES:
            raise _Limit
        if kind in ('docx','pptx','xlsx'):
            return _office(kind,data)
        if kind=='eml':
            return _mail(data)
        text = _decode(data)
        if kind in ('csv','tsv'):
            if text.count(',' if kind=='csv' else '\t') > 150000:
                raise _Limit
            return _table(kind, text)
        if kind=='json':
            return pack(kind,_json_items(text))
        return pack(kind,_lines(text))
    except _Limit:
        return _result(kind,'skipped','Attachment exceeds the local size or complexity limit.')
    except _Restricted:
        return _result(kind,'restricted','Encrypted or active content was not read.')
    except (ValueError, LookupError, TypeError, RecursionError, OverflowError, csv.Error,
            ET.ParseError, zipfile.BadZipFile, zlib.error, OSError, RuntimeError, EOFError, MessageError):
        return _result(kind,'unavailable','Could not safely decode this attachment.')
