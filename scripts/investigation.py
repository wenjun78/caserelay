"""Minimize optional Jira comments and extract reported facts without inferring a solution."""
import re

import knowledge as kb

LIMIT = 12
PAGED_LIMIT = 48
_LABEL = re.compile(r'[A-Za-z\u3400-\u9fff](?:[A-Za-z0-9_\u3400-\u9fff.-]{0,30}[A-Za-z0-9_\u3400-\u9fff-])?')
_PRIVATE = re.compile(
    r'(?i)@|＠|\[~|://|\bwww\.|\b(?:\d{1,3}\.){3}\d{1,3}\b|(?:\d[\s().+-]*){9,}|'
    r'password|passwd|passcode|\bpwd\b|auth(?:orization)?\s*[:=]|bearer|credential|'
    r'api[-_ ]?key|ssh[-_ ]?key|token|secret|private|restricted|confidential|internal only|'
    r'jdbc:|-----BEGIN|[a-z0-9_+/=-]{40,}|密码|密钥|口令|内部可见|内部备注|保密')
_QUERY = re.compile(r'(?i)\b(?:select|insert|delete|alter|update|drop|create|merge)\b.*\b(?:into|from|table|set)\b')
_STOP = re.compile(r'(?i)^\s*(?:--|>|from\s*:|on .+ wrote:|发件人[：:]|(?:best )?regards\b|此致)')
_GENERIC = re.compile(
    r'(?i)(?:(?:issue|ticket|problem) (?:is |was )?)?(?:fixed|resolved|done|closed|verified|'
    r'confirmed|solved|complete|passed|ok|n/?a|none|unknown|pending|tbd|not applicable|'
    r'已?解决|已?修复|已?完成|已?验证|已?关闭|通过|无|未知|待确认|未确认)[.!。！ ]*')
# Only explicit labels become categorized claims. Free prose remains a review candidate.
_OUTCOME = re.compile(
    r'(?i)\b(?:root cause|caused by|due to|identified|diagnosed|reproduced|deployed|rollback|'
    r'rolled back|resolved|resolution|fix(?:ed)?|corrected|patched|repaired|updated|refreshed|'
    r'restored|cleared|reprocessed|restarted|re-?ran|re-?synced|reloaded|recalculated|'
    r'workaround|verified|validated|tested|confirmed|reconciled|rechecked|validation)\b|'
    r'根因|原因|修复|验证|已解决|排查|复现|处理方法|已恢复|已更新|已重跑|已补录|核实|已确认|已重新')
_ROLE = re.compile(r'(?i)\b(?:pricer|pricing|price|cost|system)\s+(?:owner|focal|lead|contact)\b|'
                   r'\bpricer\b|定价人|定价员|定价负责人|价格负责人|成本负责人|系统负责人')
_REQUEST = re.compile(r'(?i)^(?:request|question|请求|问题|提问)\s*[:：]\s*\S.{3,}$')
_CATEGORIES = {
    'cause': ('root cause', 'cause', 'diagnosis', 'rca', '根因', '原因', '根本原因'),
    'resolution': ('resolution', 'fix', 'solution', 'workaround', '处理方法', '修复', '解决方案', '解决方法'),
    'verification': ('verification', 'validation', 'verified', '验证', '核实', '验证结果'),
}
_FIELDS = {label: field for field, names in _CATEGORIES.items() for label in names}
_CANONICAL = {'cause': 'Root cause', 'resolution': 'Resolution', 'verification': 'Verification'}
_PAIR = re.compile(r'^([^:：]{1,22})\s*[:：]\s*(.+)$')


def labels(values):
    """Short literal Jira tags only. Never manufacture labels from case content."""
    if not isinstance(values, list):
        return []
    return kb.uniq(v for v in values if isinstance(v, str) and _LABEL.fullmatch(v)
                   and '..' not in v and not _PRIVATE.search(v) and not kb.SKIP.search(v)
                   and not re.search(r'\d{6}|[a-fA-F0-9]{16}', v))[:20]


def _public(comment):
    if not isinstance(comment, dict) or comment.get('visibility') is not None:
        return False
    if any(comment.get(k, True) is not True for k in ('public', 'jsdPublic', 'isPublic')):
        return False
    if any(comment.get(k) for k in ('internal', 'isInternal', 'private', 'isPrivate',
                                    'restricted', 'isRestricted', 'restrictedTo')):
        return False
    # Jira Service Management can place internal visibility in a comment property.
    props = comment.get('properties', [])
    if not isinstance(props, list):
        return False
    for item in props:
        if not isinstance(item, dict):
            return False
        if item.get('key') in ('sd.public.comment', 'jira.servicedesk.internal.comment'):
            value = item.get('value')
            if not isinstance(value, dict) or value.get('internal') is not False:
                return False
    return True


def _pair(line):
    match = _PAIR.fullmatch(line)
    return (_FIELDS.get(match[1].strip().casefold()), match[2].strip()) if match else (None, line)


def outcome(line):
    return bool(_OUTCOME.search(line) and not _GENERIC.fullmatch(line)
                and not _REQUEST.match(line) and not line.endswith(('?', '？')))


def role(line):
    return bool(_ROLE.search(line) and not _PRIVATE.search(line) and not kb.SKIP.search(line))


def sensitive(line):
    return bool(_PRIVATE.search(line))


def _excerpt(body):
    # Skip mixed sensitive messages entirely. Do not join an unsafe line to safe context.
    if len(body) > 1500 or _PRIVATE.search(body) or kb.SKIP.search(body) or _QUERY.search(body):
        return []
    lines = []
    for raw in body.splitlines():
        line = ' '.join(raw.split())
        if _STOP.search(line):
            break
        kind, value = _pair(line)
        if (0 < len(line) <= 420 and not _GENERIC.fullmatch(value)
                and (kind or kb.ATTR.fullmatch(line) or outcome(line) or _ROLE.search(line) or _REQUEST.match(line)
                     or any(rx.search(line) for _, rx in kb.CUES))):
            lines.append(line)
        else:
            lines.append('')  # Keep offsets within the selected excerpt.
    while lines and not lines[-1]:
        lines.pop()
    return lines


def comments(bundle, plain, utc, limit=LIMIT):
    """Filter one returned window before retaining any excerpt. No network access."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get('comments'), list):
        return [], 'partial'
    raw = bundle['comments']
    total = bundle.get('total', len(raw))
    partial = (type(total) is not int or total != len(raw) or bool(bundle.get('startAt'))
               or bundle.get('isLast') is False or bool(bundle.get('nextPage')))
    captured = []
    for comment in raw:
        if not _public(comment):
            continue
        try:
            body = plain(comment.get('body'))
        except ValueError:
            partial = True
            continue
        lines = _excerpt(body)
        if not lines:
            if len(body) > 1500:
                partial = True
            continue
        try:
            date = utc(comment.get('created'))
        except ValueError:
            date = ''  # No creation time was supplied. Never substitute the issue update time.
        captured.append((date, lines))
    captured.sort(key=lambda pair: pair[0])
    if len(captured) > limit:
        partial = True
    return captured[-limit:], 'partial' if partial else 'selected' if captured else 'empty'


def extract(row, lines):
    """Line numbers refer to the same normalized Jira text used by knowledge.from_source."""
    result = dict(thread=[], cause=[], resolution=[], verification=[], coverage=row['comment_coverage'])
    if 'comment_pagination' in row:
        result['pagination'] = row['comment_pagination']
    limit = PAGED_LIMIT if 'pagination' in result else LIMIT
    dates = {}
    for ref in row['comment_ranges']:
        for n in range(ref['line'], ref['last'] + 1):
            dates[n] = ref['date']
        for n in range(ref['line'], ref['last'] + 1):
            if lines[n - 1].strip():
                result['thread'].append(dict(line=n, date=ref['date'], text=lines[n - 1].strip()))
                break
    for n, raw in enumerate(lines, 1):
        line = raw.strip()
        field, value = _pair(line)
        if not field:
            continue
        if (_GENERIC.fullmatch(value) or _PRIVATE.search(line) or _QUERY.search(line)
                or len(line) > 420):
            lines[n - 1] = ''
            continue
        if len(result[field]) < limit:
            result[field].append(dict(line=n, date=dates.get(n, ''), text=line))
        if not kb.ATTR.fullmatch(line):
            lines[n - 1] = _CANONICAL[field] + ': ' + value
    return result, dates
