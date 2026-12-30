"""Conservative offline SQL template discovery. No SQL execution or driver imports.

This is a lexer with a small set of statement rules, not a dialect parser or
a guarantee of anonymization. Identifiers are intentionally retained.
"""
import re

_NAME = r'(?:[\w#@$][\w#$@]*|\[[\w #$@-]+\]|`[\w #$@-]+`|"[\w #$@-]+")'
_QUAL = _NAME + r'(?:[ \t]*\.[ \t]*' + _NAME + r'){0,3}'
_MENTION = re.compile(
    r'(?im)^\s*(?:[>*-]\s*)*(?:tables?(?:[ \t]+names?)?|表名|表名称|数据表(?:名)?|库表(?:名)?)'
    r'[ \t]*[:：=][ \t]*(' + _QUAL + r'(?:[ \t]*[,，、][ \t]*' + _QUAL + r')*)'
    r'(?=[ \t\r\n;。]|$)')
_RISK = re.compile(
    r'(?i)password|passwd|credential|secret|private_?key|api_?key|access_?key|'
    r'auth_?token|access_?token|refresh_?token|connection_?string|'
    r'\b(?:pwd|token|login|identified|bearer|authorization|openrowset|opendatasource|'
    r'dblink|external|linkedserver|openquery|connect|execute|exec)\b|密码|密钥')
_ID = re.compile(_NAME)
_START = re.compile(r'(?i)^(?:with|select|insert|replace|delete|update|merge|create|alter|drop|truncate|use)\b')
_LABEL = re.compile(
    r'(?i)^(?:(?:[-*]|\d+[.)])\s+)?(?:(?:.{0,50}?(?:sql(?:语句)?|query|statement|语句|查询|示例|如下))\s*[:：]\s*)?')
_CONT = re.compile(
    r'(?i)^(?:(?:from|where|and|or|having|inner|left|right|full|cross|outer|natural|join|'
    r'on|using|into|order|group|limit|offset|fetch|union|intersect|except|minus|set|as|'
    r'values|when|then|else|end|case|returning|output|qualify|window|partition|over|apply|'
    r'for(?=\s+(?:update|share|json|xml|system_time)\b)|option|distinct|top)\b(?!\s*[:：])|[(),+*/=<>.-])')
_TOKEN = re.compile(
    r"""(?ix)\s+|--|/\*|\*/|\$[a-z_0-9]*\$|n?q'\S|(?:n|e|b|x|_utf8mb4|_utf8)?'|
    \[(?:[^\]]|\]\])*\]|`(?:[^`]|``)*`|"(?:\\.|""|[^"\\])*"|
    0x[0-9a-f_]+|0b[01_]+|0o[0-7_]+|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:e[+-]?[\d_]+)?|
    [^\W\d][\w$\#]*|[\#@][\w$\#@]+|[:$]\w+|::|<>|!=|>=|<=|\|\||->>?|.""")
_VERBS = set('SELECT UPDATE DELETE INSERT MERGE REPLACE'.split())
_DDL = set('CREATE ALTER DROP TRUNCATE'.split())
_STOP = set(('AS WHERE ON USING ORDER GROUP LIMIT BY HAVING SET VALUES WITH UNION JOIN LEFT '
             'RIGHT FULL CROSS OUTER INNER INTO FROM AND OR WHEN THEN END RETURNING OUTPUT '
             'OFFSET FETCH EXCEPT INTERSECT SELECT UPDATE DELETE INSERT MERGE REPLACE').split())


def _unquote(s):
    return s[1:-1] if s[:1] in ('[', '"', '`') else s


def _unique(names):
    return list(dict.fromkeys(names))


def table_mentions(text):
    """Collect explicitly labelled table names only. Do not infer names from prose."""
    names = []
    for match in _MENTION.finditer(text):
        if _RISK.search(match.group()):
            continue
        for name in re.split('[,，、]', match[1]):
            parts = re.split(r'\s*\.\s*', name.strip())
            if _unquote(parts[-1]).lower() != 'your_table' and not any(p[0].isdigit() or p[0] == '@' for p in parts):
                names.append('.'.join(map(_unquote, parts)))
    return _unique(names)


def _lex(line, state, previous=''):
    """Keep state across lines so comments and strings cannot become SQL."""
    out, pos = [], 0
    while pos < len(line):
        if isinstance(state, int):
            mark = re.compile(r'/\*|\*/').search(line, pos)
            if not mark:
                break
            state += 1 if mark[0] == '/*' else -1
            if state == 0:
                state = ''
            pos = mark.end()
            continue
        if state:
            end = line.find(state, pos)
            if end < 0:
                break
            pos = end + len(state)
            if state in ("'", '"'):
                if end and line[end - 1] == '\\':
                    # Backslash escaping differs by dialect, reject ambiguous statements.
                    out.append('\0')
                    continue
                if line[pos:pos + 1] == state:
                    pos += 1
                    continue
            state = ''
            continue
        match = _TOKEN.match(line, pos)
        tok, pos = match.group(), match.end()
        if tok.isspace():
            continue
        prior = out[-1].upper() if out else previous
        if tok == '--' or tok.startswith('#') and prior not in (
                'JOIN', 'FROM', 'INTO', 'UPDATE', 'TABLE', 'INSERT', 'MERGE', 'USING', 'EXISTS', ','):
            break
        if tok == '/*':
            state = 1
            continue
        if tok.lower().startswith(("q'", "nq'")):
            # Oracle alternative quoting allows apostrophes within the value.
            delim = tok[-1]
            state = {'[': ']', '{': '}', '<': '>', '(': ')'}.get(delim, delim) + "'"
            out.append('?')
        elif tok == '"':
            # Never re-interpret subsequent lines of a literal as statements.
            state = '"'
            out.append('?')
        elif tok.startswith('"') and not _ID.fullmatch(tok):
            out.append('?')
        elif tok.startswith('[') and re.fullmatch(r'\[[+\- \d_]+\]', tok):
            out.append('[?]')
        elif tok.endswith("'") or (tok.startswith('$') and tok.endswith('$') and len(tok) >= 2):
            state = "'" if tok.endswith("'") else tok
            out.append('?')
        elif tok[0].isdigit() or (tok.startswith('.') and len(tok) > 1) or tok.upper() in ('TRUE', 'FALSE'):
            out.append('?')
        elif tok.startswith(('[', '`', '"')) and not _ID.fullmatch(tok):
            out.append('\0')
        else:
            out.append(tok)
    return out, state


def _name(tokens, i):
    parts = []
    while i < len(tokens) and _ID.fullmatch(tokens[i]) and tokens[i].upper() not in _STOP:
        parts.append(_unquote(tokens[i]))
        i += 1
        if tokens[i:i+1] != ['.']:
            break
        i += 1
        if tokens[i:i+1] == ['.']:
            parts.append('')
            i += 1
    return '.'.join(parts), i


def _structure(tokens):
    """Index balanced parentheses and CTE declarations, including nested WITHs."""
    depth, stack, close, ctes = [], [], {}, set()
    valid = True
    for i, t in enumerate(tokens):
        if t == ')':
            if stack:
                close[stack.pop()] = i
            else:
                valid = False
        depth.append(len(stack))
        if t == '(':
            stack.append(i)
    u = [t.upper() for t in tokens] + [''] * 4
    for i in range(len(tokens)):
        if u[i] != 'WITH':
            continue
        j = i + 1 + int(u[i+1] == 'RECURSIVE')
        while j < len(tokens):
            name, j = _name(tokens, j)
            if not name:
                break
            if j in close:
                j = close[j] + 1
            if u[j] != 'AS':
                break
            j += 1
            if u[j] == 'NOT':
                j += 1
            if u[j] == 'MATERIALIZED':
                j += 1
            if u[j] != '(':
                break
            ctes.add(name.upper())
            if j not in close or u[close[j] + 1] != ',':
                break
            j = close[j] + 2
    return u, depth, ctes, valid and not stack


def _tables(tokens, kind, u, depth, ctes):
    names, aliases, relation_ids, from_levels = [], set(), set(), set()
    functions = set()
    for i in range(len(tokens)):
        t, level = u[i], depth[i]
        if t == '(' and u[i-1] in ('TRIM', 'SUBSTRING', 'EXTRACT', 'OVERLAY'):
            functions.add(level + 1)
        if t == ')':
            functions.discard(level + 1)
            from_levels.discard(level + 1)
        if t == 'FROM' and (level in functions or u[i-1] in ('DISTINCT', 'SYSTEM_TIME')):
            continue
        if t in {'WHERE', 'ON', 'SET', 'GROUP', 'ORDER', 'HAVING', 'LIMIT', 'UNION'}:
            from_levels.discard(level)
        if t == 'FROM':
            from_levels.add(level)
        if t == ',' and level in from_levels:
            pass
        elif t in ('FROM', 'JOIN', 'INTO'):
            pass
        elif t == 'USING' and kind in ('MERGE', 'DELETE'):
            pass
        elif t in ('UPDATE', 'REPLACE', 'INSERT', 'MERGE') and t == kind and not level:
            if u[i+1] in ('INTO', 'SET', 'VALUES') or u[i-1] == 'THEN':
                continue
        elif kind in _DDL and t in ('TABLE', 'VIEW', 'TRUNCATE'):
            if u[i+1] == 'TABLE':
                continue
        else:
            continue
        j = i + 1
        while u[j] in ('IF', 'NOT', 'EXISTS', 'ONLY', 'IGNORE', 'OVERWRITE', 'LATERAL'):
            j += 1
        name, end = _name(tokens, j)
        if not name or name.startswith('@') or name.upper() in ctes or name.upper().split('.')[-1] == 'YOUR_TABLE':
            continue
        if t in ('FROM', 'JOIN', 'USING', ',') and u[end] == '(':
            continue  # derived/table-valued function
        names.append((name, t == 'UPDATE'))
        relation_ids.update(range(j, end))
        if t in ('FROM', 'JOIN', 'USING', ','):
            k = end + int(u[end] == 'AS')
            if k < len(tokens) and _ID.fullmatch(tokens[k]) and u[k] not in _STOP:
                aliases.add(_unquote(tokens[k]).upper())
    return _unique(n for n, target in names if not target or n.upper() not in aliases), relation_ids


def _template(tokens, relation_ids):
    safe = []
    for i, t in enumerate(tokens):
        # Double quotes also denote strings in several dialects.
        if t.startswith('"') and i not in relation_ids:
            # A trailing period in a pasted message does not qualify a name.
            left = i >= 2 and tokens[i-1] == '.' and _ID.fullmatch(tokens[i-2])
            right = (i + 2 < len(tokens) and tokens[i+1] == '.'
                     and (tokens[i+2] == '*' or _ID.fullmatch(tokens[i+2])))
            if not left and not right:
                t = '?'
        safe.append(t)
    return re.sub(r'\s+([),.])|([(\.])\s+', r'\1\2', ' '.join(safe)).replace('. ', '.')


def _record(tokens, db, line, trusted, closed):
    if not tokens or '\0' in tokens or _RISK.search(' '.join(tokens)):
        return
    u, depth, ctes, balanced = _structure(tokens)
    kind = u[0]
    if kind == 'WITH':
        kind = next((u[i] for i in range(len(tokens)) if not depth[i] and u[i] in _VERBS), '')
    if kind in _DDL:
        head = u[1:6]
        if kind != 'TRUNCATE' and not any(t in ('TABLE', 'VIEW') for t in head):
            return
        if set(head) & {'USER', 'ROLE', 'SERVER', 'DATABASE', 'PROCEDURE', 'FUNCTION'}:
            return
    elif kind not in _VERBS:
        return
    if kind == 'UPDATE' and 'SET' not in u or kind == 'DELETE' and 'FROM' not in u:
        return
    if kind in ('INSERT', 'REPLACE') and not {'VALUES', 'INTO', 'SELECT', 'SET'} & set(u):
        return
    if kind == 'MERGE' and 'USING' not in u:
        return
    tables, ids = _tables(tokens, kind, u, depth, ctes)
    if not trusted and kind == 'SELECT':
        if 'FROM' not in u and 'INTO' not in u and u[1] not in ('?', '*') and u[2] != '(':
            return
        if any(u[i] == 'FROM' and u[i+1] in ('THE', 'A', 'AN', 'YOUR', 'THIS', 'OUR')
               and u[i+2] and u[i+2] not in _STOP and _ID.fullmatch(u[i+2])
               for i in range(len(tokens))):
            return
    last = tokens[-1].upper()
    dangling = last in (_STOP - {'END'}) | {'(', ',', '.', '=', '>', '<', '>=', '<=', '!=', '<>', '+', '-', '/', '...'}
    complete = bool(closed and balanced and not dangling and '…' not in tokens and '. . .' not in ' '.join(tokens))
    if kind in ('INSERT', 'REPLACE') and not {'SELECT', 'VALUES', 'SET', 'DEFAULT'} & set(u):
        complete = False
    return dict(sql=_template(tokens, ids), kind=kind, tables=tables,
                database=db, complete=complete, line=line)


def extract_sql(text, standalone=False):
    """Return redacted statement templates in source order with 1-based line numbers."""
    records, tokens, state, db, line_no, fenced = [], [], '', '', 0, False
    depth = 0

    def flush():
        nonlocal db, depth
        depth = 0
        if tokens and tokens[0].upper() == 'USE':
            name, end = _name(tokens, 1)
            if name and end == len(tokens) and not _RISK.search(name):
                db = name
        else:
            record = _record(tokens, db, line_no, standalone or fenced, not state)
            if record:
                records.append(record)
        tokens.clear()

    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip('\ufeff')
        if not standalone:
            line = re.sub(r'^(?:>\s*)+', '', line)
        if not state:
            if not line:
                continue
            if re.fullmatch(r'(?i)(?:```|~~~|\{code[^}]*\}|\{noformat\})(?:[\w-]+)?', line):
                flush()
                fenced = not fenced
                continue
            if re.fullmatch(r'(?i)GO(?:\s+\d+)?(?:\s*--.*)?', line):
                flush()
                continue
            if not standalone and not _START.match(line):
                line = _LABEL.sub('', line, 1)
            if tokens:
                first = tokens[0].upper()
                prev = tokens[-1].upper()
                if re.match(r'(?i)^(?:on .{1,160}wrote[:：]|(?:from|to|cc|sent|subject)\s*[:：])', line):
                    flush()
                    continue
                if _START.match(line):
                    verb = _START.match(line)[0].upper()
                    related = (depth > 0 or prev in ('(', 'UNION', 'ALL', 'AS', 'EXCEPT', 'INTERSECT', 'THEN', 'ELSE')
                               or first == 'WITH' and prev == ')'
                               or first in ('INSERT', 'REPLACE', 'MERGE') and verb == 'SELECT'
                               and not any(t.upper() == 'SELECT' for t in tokens)
                               or verb == 'WITH' and '(' in line and re.match(r'(?i)WITH\s*\(', line))
                    if not related:
                        flush()
                elif not (standalone or fenced or _CONT.match(line)
                          or prev in ('SELECT', ',', '.', 'FROM', 'JOIN', 'WHERE', 'SET', 'BY', '=', 'AS', '(', 'WITH', 'INTO')
                          or depth > 0):
                    flush()
            if not tokens and not (_START.match(line) or line.startswith(('/*', ';'))
                                   or re.match(r'(?i)^(?:set|prepare|declare|execute|grant|revoke|call)\b', line)):
                continue
        parts, state = _lex(line, state, tokens[-1].upper() if tokens else '')
        for tok in parts:
            depth += int(tok == '(') - int(tok == ')')
            if tok == ';':
                flush()
            elif not tokens:
                if _START.fullmatch(tok):
                    tokens.append(tok)
                    line_no = n
                else:
                    tokens.append('\0')  # ignore unsupported statements through delimiter
            else:
                tokens.append(tok)
    flush()
    return records
