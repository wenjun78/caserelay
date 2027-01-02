"""Read-only bounded Jira search. The caller supplies a trusted HTTPS GET transport.

The window is based on "updated" so a reopened old incident re-enters the index.
A complete, validated set is returned before any records are yielded. Treat the
result as scoped evidence and replace the previous Jira snapshot atomically.
"""
from datetime import datetime, timezone
from hashlib import sha256
import re
from urllib.parse import urlsplit

import investigation
import attachments

_FIELDS = 'summary,description,created,updated,project,status,resolution,labels,priority,issuetype'
_PROJECT = re.compile(r'[A-Z][A-Z0-9_]{0,31}')
_PAGES = 500
_COMMENT_LIMIT = 200
_COMMENT_PAGES = 20
_COMMENT_SIZE = 50


def validate(cfg):
    """Validate the fixed scope before any request. No user-supplied JQL."""
    if not isinstance(cfg, dict) or cfg.get('kind') not in ('cloud', 'datacenter'):
        raise ValueError('Select Jira cloud or datacenter.')
    base = cfg.get('base_url')
    if (not isinstance(base, str) or len(base) > 500 or
            not re.fullmatch(r'https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~-]+)*/?', base)):
        raise ValueError('Use the approved HTTPS Jira base URL, with optional context path.')
    parsed = urlsplit(base)
    if (not parsed.hostname or parsed.port == 0 or
            any(p in ('.', '..') for p in parsed.path.split('/')) or
            any(not label or label.startswith('-') or label.endswith('-')
                for label in parsed.hostname.split('.'))):
        raise ValueError('Invalid Jira hostname, port or context path.')
    projects = cfg.get('projects')
    if not (isinstance(projects, list) and 1 <= len(projects) <= 20
            and all(isinstance(p, str) and _PROJECT.fullmatch(p) for p in projects)
            and len(set(projects)) == len(projects)):
        raise ValueError('Specify 1 to 20 distinct uppercase Jira project keys.')
    for name, limit in [('days', 365), ('max_issues', 10000)]:
        if type(cfg.get(name)) is not int or not 1 <= cfg[name] <= limit:
            raise ValueError(f'Jira {name} must be an integer from 1 to {limit}.')
    if type(cfg.get('include_routing', True)) is not bool:
        raise ValueError('Jira include_routing must be a boolean.')
    if type(cfg.get('include_attachments',False)) is not bool:
        raise ValueError('Jira include_attachments must be a boolean.')
    if type(cfg.get('include_comments', False)) is not bool:
        raise ValueError('Jira include_comments must be a boolean.')
    if type(cfg.get('page_comments', False)) is not bool:
        raise ValueError('Jira page_comments must be a boolean.')
    if cfg.get('page_comments') and not cfg.get('include_comments'):
        raise ValueError('Paged discussion requires include_comments.')
    if type(cfg.get('include_worklogs', False)) is not bool:
        raise ValueError('Jira include_worklogs must be a boolean.')


def _utc(value):
    if not isinstance(value, str):
        raise ValueError('Missing Jira timestamp.')
    try:
        val = re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', value)
        stamp = datetime.fromisoformat(val.removesuffix('Z') + ('+00:00' if val.endswith('Z') else ''))
        if stamp.tzinfo is None:
            raise ValueError
        return stamp.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')
    except (ValueError, OverflowError):
        raise ValueError('Jira timestamp must include an offset.') from None


def _plain(value):
    """Use only body text from ADF. Ignore metadata, link targets, mentions and media."""
    if value is None:
        return ''
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict) or value.get('type') != 'doc':
        raise ValueError('Unexpected Jira text field format.')
    out = []

    def visit(node, depth):
        if depth > 40 or not isinstance(node, dict):
            raise ValueError('Invalid Jira document structure.')
        typ = node.get('type')
        if typ == 'text':
            if not isinstance(node.get('text'), str):
                raise ValueError('Malformed Jira text node.')
            out.append(node['text'])
        elif typ == 'hardBreak':
            out.append('\n')
        elif typ in ('mention', 'media', 'mediaSingle', 'mediaGroup', 'inlineCard', 'blockCard'):
            out.append(' ')
        else:
            content = node.get('content', [])
            if not isinstance(content, list):
                raise ValueError('Invalid Jira document content.')
            for child in content:
                visit(child, depth + 1)
            if typ in ('paragraph', 'codeBlock', 'heading', 'listItem', 'tableCell', 'blockquote'):
                out.append('\n')

    visit(value, 0)
    return ''.join(out).strip()


def _excluded(label):
    """Administrative closure is not evidence of a successful fix."""
    return isinstance(label, str) and label.strip().casefold() in {
        'duplicate', 'cancelled', 'canceled', 'invalid', 'rejected', 'declined',
        "won’t fix", "won't fix", 'wont fix', "won't do", "won’t do", 'wont do',
        'cannot reproduce', 'could not reproduce', 'not a bug', 'not an issue',
        '重复', '重复问题', '重复工单', '取消', '已取消', '拒绝', '无效', '不予处理', '无法复现'}


def _routing(fields, created, updated, excluded):
    """Collect eligible assignee display names and issue-level durations only."""
    out = {}
    if excluded:
        out['exclude'] = True
    seconds = fields.get('timespent')
    if type(seconds) is int and 0 < seconds < 2**53:
        out['work_hours'] = seconds / 3600
    if fields.get('resolutiondate') is not None:
        try:
            ended = _utc(fields['resolutiondate'])
            if not created <= ended <= updated:
                raise ValueError
            start, end = [datetime.fromisoformat(d.replace('Z', '+00:00')) for d in (created, ended)]
            out.update(ended=ended, elapsed_hours=(end - start).total_seconds()/3600)
        except ValueError:
            # Never estimate elapsed time from the last update or rely on an invalid date.
            out['exclude'] = True
    person = fields.get('assignee')
    if (not isinstance(person, dict) or person.get('active', True) is not True or
            person.get('accountType', 'atlassian') != 'atlassian'):
        return out
    name = person.get('displayName')
    if not isinstance(name, str):
        return out
    name = ' '.join(name.split())
    ids = [person.get(k) for k in ('accountId', 'key', 'name')]
    ids = [value.strip() for value in ids if isinstance(value, str) and value.strip()]
    if (not ids or not name or len(name) > 90 or not any(c.isalpha() for c in name)
            or any(not (c.isalpha() or c in " .,-’'·|()") for c in name)
            or name.casefold() in {value.casefold() for value in ids}
            or re.search(r'(?i)\b(?:bot|inactive|deleted|former user|unassigned|automation|anonymous)\b', name)):
        return out
    # Group in memory without passing through usernames, email addresses or raw API identities.
    out.update(name=name, identity=sha256(ids[0].encode('utf-8')).hexdigest())
    return out


def display_field(value):
    name=value.get('name') if isinstance(value,dict) else None
    if not isinstance(name,str) or not 0<len(name)<=60 or investigation.sensitive(name):
        return ''
    return ' '.join(name.split())


def _worklog_day(value, created):
    """Keep one UTC date from a complete visible worklog page, never the bodies.

    Missing fields, partial pages, malformed dates and explicitly restricted
    records cannot support a claim that there have been no recent entries.
    """
    if not isinstance(value, dict):
        return {'coverage': 'unknown'}
    rows = value.get('worklogs')
    total = value.get('total')
    offset = value.get('startAt')
    if (not isinstance(rows, list) or type(total) is not int or total != len(rows)
            or type(offset) is not int or offset != 0 or total > 10000
            or value.get('isLast', True) is not True):
        return {'coverage': 'unknown'}
    latest = None
    for row in rows:
        if (not isinstance(row, dict) or row.get('visibility') is not None
                or row.get('public', True) is not True or row.get('jsdPublic', True) is not True):
            return {'coverage': 'unknown'}
        try:
            # Backdated work may have started earlier. Use when the entry was made.
            at = _utc(row.get('created'))
        except ValueError:
            return {'coverage': 'unknown'}
        if at < created:
            return {'coverage': 'unknown'}
        if latest is None or at > latest:
            latest = at
    return {'coverage': 'complete', 'last_day': latest[:10] if latest else None}


def comment_url(cfg, key):
    """Build an issue URL from the fixed site, REST version and an in-scope key."""
    if (not cfg.get('page_comments') or not cfg.get('include_comments')
            or not isinstance(key, str) or not re.fullmatch(r'[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*', key)
            or key.partition('-')[0] not in cfg['projects']):
        raise ValueError('Discussion reading requires an approved issue key.')
    version = 3 if cfg['kind'] == 'cloud' else 2
    return cfg['base_url'].rstrip('/') + f'/rest/api/{version}/issue/{key}/comment'


def comment_query(offset):
    if type(offset) is not int or not 0 <= offset < _COMMENT_LIMIT:
        raise ValueError('Invalid discussion offset.')
    return dict(startAt=offset, maxResults=min(_COMMENT_SIZE, _COMMENT_LIMIT - offset),
                orderBy='-created', expand='properties')


def _discussion(inline, key, reader):
    """Select from a complete inline window or restart at zero on the comment endpoint.

    Discard each page after filtering. Never follow a Jira-supplied continuation URL.
    Pagination drift fails the complete sync. A deliberate per-issue cap is visible.
    """
    pages = scanned = 0
    total = None
    selected = []
    partial = False
    if (isinstance(inline, dict) and isinstance(inline.get('comments'), list)
            and type(inline.get('total')) is int and inline['total'] == len(inline['comments'])
            and inline['total'] <= _COMMENT_LIMIT and type(inline.get('startAt')) is int
            and inline['startAt'] == 0 and inline.get('isLast', True) is True
            and not inline.get('nextPage')):
        scanned = total = inline['total']
        selected, status = investigation.comments(inline, _plain, _utc, investigation.PAGED_LIMIT)
        partial = status == 'partial'
    else:
        if reader is None:
            raise ValueError('Paged comments require the configured Jira reader.')
        ids = set()
        while pages < _COMMENT_PAGES and scanned < _COMMENT_LIMIT:
            page = reader(key, scanned)
            pages += 1
            if (not isinstance(page, dict) or page.get('errors') or page.get('errorMessages')
                    or page.get('warningMessages') or not isinstance(page.get('comments'), list)
                    or type(page.get('total')) is not int or page['total'] < 0
                    or (total is not None and page['total'] != total)
                    or type(page.get('startAt')) is not int or page['startAt'] != scanned):
                raise ValueError('Invalid or shifted Jira discussion page. Retry the complete sync.')
            total = page['total']
            comments = page['comments']
            if (len(comments) > comment_query(scanned)['maxResults']
                    or scanned + len(comments) > total or (not comments and scanned < total)):
                raise ValueError('Missing or inconsistent Jira discussion page.')
            for comment in comments:
                cid = comment.get('id') if isinstance(comment, dict) else None
                if (type(cid) not in (str, int) or not str(cid).strip()
                        or len(str(cid)) > 128 or str(cid) in ids):
                    raise ValueError('Missing or repeated Jira comment identity. Retry the complete sync.')
                ids.add(str(cid))
            scanned += len(comments)
            if (page.get('isLast', scanned == total) is not (scanned == total)
                    or scanned == total and page.get('nextPage')):
                raise ValueError('Inconsistent final Jira discussion page.')
            # A single page's total is validated above. Filter it as a separate window.
            evidence, status = investigation.comments({'comments': comments}, _plain, _utc, _COMMENT_SIZE)
            partial |= status == 'partial'
            selected.extend(evidence)
            if scanned == total:
                break
        partial |= scanned < total or len(selected) > investigation.PAGED_LIMIT
        selected.sort(key=lambda pair: pair[0])
        selected = selected[-investigation.PAGED_LIMIT:]
    coverage = 'partial' if partial or (scanned and not selected) else 'selected' if selected else 'empty'
    metadata = dict(mode='paged', pages=pages, scanned=scanned, total=total,
                    retained=len(selected), truncated=partial)
    return selected, coverage, metadata


def _record(row, cfg, reader=None):
    if not isinstance(row, dict) or not isinstance(row.get('fields'), dict):
        raise ValueError('Incomplete Jira issue.')
    f = row['fields']
    key = row.get('key')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*', key):
        raise ValueError('Missing or malformed Jira issue key.')
    project = key.split('-', 1)[0]
    if project not in cfg['projects'] or ('project' in f and (
            not isinstance(f['project'], dict) or f['project'].get('key') != project)):
        raise ValueError('Jira returned an issue outside the requested projects.')
    title = f.get('summary')
    if not isinstance(title, str) or not title.strip():
        raise ValueError('Missing Jira issue summary.')
    status = f.get('status')
    category = status.get('statusCategory') if isinstance(status, dict) else None
    category_key = category.get('key') if isinstance(category, dict) else None
    resolution = f.get('resolution')
    label = resolution.get('name') if isinstance(resolution, dict) else None
    # A reopened ticket can retain an old resolution. The current category takes precedence.
    done = (category_key == 'done') if category_key else bool(label)
    parts = [_plain(f.get('description'))]
    if isinstance(label, str) and label:
        parts.append(('Jira resolution field' if done else 'Prior resolution field on open ticket')
                     + ' — ' + label)
    # Share line coordinates with both the investigation and the evidence cards.
    lines = '\n\n'.join(p for p in parts if p).splitlines()
    created, updated = _utc(f.get('created')), _utc(f.get('updated'))
    if updated < created:
        raise ValueError('Jira update predates creation.')
    ranges, coverage, pagination = [], 'disabled', None
    if cfg.get('include_comments'):
        if cfg.get('page_comments'):
            selected, coverage, pagination = _discussion(f.get('comment'), key, reader)
        else:
            selected, coverage = investigation.comments(f.get('comment'), _plain, _utc)
        for date, excerpt in selected:
            if lines:
                lines.append('')
            lines.append('Reported in a Jira comment')
            start = len(lines) + 1
            lines.extend(excerpt)
            ranges.append(dict(line=start, last=len(lines), date=date))
    record = {'id': 'jira:' + key, 'source': key, 'title': title.strip(),
              'text': '\n'.join(lines), 'when': created, 'updated': updated,
              'comment_ranges': ranges, 'comment_coverage': coverage,
              'jira_labels': investigation.labels(f.get('labels')),
              'status': 'resolved' if done else 'open', 'tickets': [key]}
    if pagination is not None:
        record['comment_pagination'] = pagination
    excluded = done and (_excluded(label) or _excluded(status.get('name') if isinstance(status, dict) else None))
    if excluded:
        record['excluded_resolution'] = True
    record.update(priority=display_field(f.get('priority')),issue_type=display_field(f.get('issuetype')),
                  status_name=display_field(status),assignee='')
    if cfg.get('include_routing', True):
        routed=_routing(f,created,updated,excluded)
        record['assignee']=routed.get('name','')
        if 'assignee' in f and f['assignee'] is None:
            record['unassigned'] = True
        record['routing']=routed if done else {}
    if not done and cfg.get('include_worklogs'):
        record['worklog'] = _worklog_day(f.get('worklog'), created)
    if cfg.get('include_attachments'):
        record['attachments']=attachments.inventory(f.get('attachment',[]))
    return record


def snapshot(cfg, get_json):
    """Yield at most max_issues records after the last page validates.

    get_json(url, params) must enforce origin, TLS, authentication, no redirects,
    bounded responses and failure on HTTP errors. It must URL-encode params.
    """
    validate(cfg)
    cloud = cfg['kind'] == 'cloud'
    endpoint = cfg['base_url'].rstrip('/') + ('/rest/api/3/search/jql' if cloud else '/rest/api/2/search')
    projects = ', '.join(f'"{p}"' for p in cfg['projects'])
    jql = f'project IN ({projects}) AND updated >= "-{cfg["days"]}d" ORDER BY created ASC, key ASC'
    fields = _FIELDS + (',comment' if cfg.get('include_comments') else '')
    if cfg.get('include_attachments'):
        fields+=',attachment'
    if cfg.get('include_worklogs'):
        fields += ',worklog'
    if cfg.get('include_routing', True):
        fields += ',assignee,timespent,resolutiondate'
    limit = cfg['max_issues']
    seen_tokens, records = set(), {}
    token, expected, offset = None, None, 0
    discussion_pages = 0

    def read_comments(key, start):
        nonlocal discussion_pages
        if discussion_pages >= _PAGES:
            raise ValueError('Jira discussion request limit reached. Narrow the project scope or window.')
        discussion_pages += 1
        return get_json(comment_url(cfg, key), comment_query(start))

    for _ in range(_PAGES):
        query = {'jql': jql, 'fields': fields, 'maxResults': min(50, limit)}
        if not cloud:
            query['startAt'] = offset
        elif token:
            query['nextPageToken'] = token
        result = get_json(endpoint, query)
        if (not isinstance(result, dict) or not isinstance(result.get('issues'), list)
                or result.get('errors') or result.get('errorMessages') or result.get('warningMessages')):
            raise ValueError('Jira returned an error, warning or incomplete search response.')
        rows = result['issues']
        for row in rows:
            item = _record(row, cfg, read_comments)
            if item['id'] in records and (not cloud or item != records[item['id']]):
                raise ValueError('Jira results shifted during pagination. Retry the full snapshot.')
            records[item['id']] = item
            if len(records) > limit:
                raise ValueError('Jira result exceeds max_issues. Narrow the window or raise the approved cap.')
        if cloud:
            token = result.get('nextPageToken')
            if result.get('isLast') is True and token is None:
                break
            if (result.get('isLast', False) is not False or not isinstance(token, str)
                    or not token.strip() or token in seen_tokens or len(token) > 8192):
                raise ValueError('Incomplete or repeated Jira Cloud continuation. No snapshot committed.')
            seen_tokens.add(token)
        else:
            total = result.get('total')
            if (type(total) is not int or total < 0 or type(result.get('startAt')) is not int
                    or result['startAt'] != offset or (expected is not None and total != expected)):
                raise ValueError('Missing or inconsistent Jira Data Center pagination.')
            if total > limit:
                raise ValueError('Jira result exceeds max_issues. Narrow the window or raise the approved cap.')
            expected = total
            offset += len(rows)
            if offset == total:
                break
            if not rows or offset > total:
                raise ValueError('Incomplete Jira Data Center page.')
    else:
        raise ValueError('Jira page safety limit reached. Narrow the window.')
    yield from records.values()
