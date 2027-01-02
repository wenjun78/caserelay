"""Local evidence comparisons. No model calls, approvals or changes to a proposal.

Pick historical cases using visible symptom and scope only. A check comparison
can identify a literal overlap or a risk. It cannot prove a fix would work.
"""
from collections import defaultdict
import hashlib
import json
import re

import editor
import guide
import knowledge as kb

LIMIT = 40
_EMPTY = {'', 'n/a', 'none', 'pending', 'unknown', 'verified', 'tbd', 'ok', '待确认', '未知', '已验证'}
_SCOPE = {'scope', '范围'}


def _norm(text):
    return ' '.join(text.split()).casefold().rstrip('.。 ')


def _reported(ticket, *fields):
    return [e['text'].partition(': ')[2] for e in ticket.get('evidence', [])
            if e.get('field') in fields]


def _opening(ticket):
    # A summary can contain part of the closure. Never use it to pick replay cases.
    return [ticket['title']] + _reported(ticket, 'Scope', 'Symptom')


def _fingerprint(ticket):
    data = [ticket['key'], ticket.get('created'), _opening(ticket)]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def remember(db, tickets):
    """Track only a digest of the earliest observed open fields per lifecycle.

    Called in the successful snapshot transaction. The register stores no
    historical opening text. Missing cases lose their fingerprints as well.
    """
    db.execute('CREATE TABLE IF NOT EXISTS replay_intake '
               '(key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, closed INTEGER NOT NULL)')
    previous = dict(db.execute('SELECT key, closed FROM replay_intake'))
    for ticket in tickets:
        key = ticket['key']
        if ticket.get('excluded_resolution'):
            continue
        closed = previous.pop(key, None)
        if ticket['status'] == 'open' and closed != 0:
            db.execute('INSERT OR REPLACE INTO replay_intake VALUES (?,?,0)', (key, _fingerprint(ticket)))
        elif ticket['status'] == 'resolved' and closed == 0:
            db.execute('UPDATE replay_intake SET closed=1 WHERE key=?', (key,))
    db.executemany('DELETE FROM replay_intake WHERE key=?', ((key,) for key in previous))


def clusters(drafts):
    """Collect recurring outcomes. Different checks stay visible for separate decisions."""
    grouped = defaultdict(list)
    for draft in drafts:
        if draft['status'] not in {'pending', 'held', 'returned'}:
            continue
        text = draft['text']
        scope = guide._field(text, _SCOPE)
        cause = guide._field(text, editor.CAUSE)
        symptom = guide._field(text, editor.SYMPTOM)
        check = guide._field(text, editor.VERIFY)
        if any(_norm(field) in _EMPTY for field in (scope, cause, symptom, check)):
            continue
        # Preserve IDs, amounts, negations, exceptions and qualifications.
        # Only the verification can vary within a group.
        body = tuple(_norm(line) for line in text.splitlines() if line.strip()
                     and not ((match := kb.ATTR.fullmatch(line.strip())) and match[1].lower() in editor.VERIFY))
        checks = tuple(guide._fields(text, editor.VERIFY))
        grouped[draft['key'].partition('-')[0], body].append((draft['key'], scope, cause, checks))
    result = []
    for items in grouped.values():
        if len(items) < 2:
            continue
        keys = sorted(row[0] for row in items)
        variants = {row[3] for row in items}
        result.append(dict(keys=keys, count=len(keys), scope=items[0][1], cause=items[0][2],
                           check=' / '.join(items[0][3]) if len(variants) == 1 else '',
                           check_variants=len(variants)))
    return sorted(result, key=lambda group: (-group['count'], group['keys'][0]))


def _same_symptom(left, right):
    score, contained, shared = editor.overlap(left, right)
    return score >= 0.35 or (contained >= 0.6 and len(shared) >= 3)


def _applies(required, actual):
    return all(not allowed or (actual[k] and actual[k] <= allowed) for k, allowed in required.items())


def _peers(draft, tickets):
    """Rank only by scope, symptom overlap and a stable tie break. Never rank by outcome."""
    source = next((t for t in tickets if t['key'] == draft['key']), None)
    if not source or source['status'] != 'resolved' or source.get('excluded_resolution'):
        return []
    skip = set(draft.get('sources', [])) | {draft['key']}
    for text in (draft['text'], draft.get('before', '')):
        skip.update(s.upper() for s in guide._KEY.findall(text))
    project = draft['key'].partition('-')[0]
    original = editor._scope(' '.join(_opening(source)))
    restrictions = set(guide._fields(draft['text'], _SCOPE))
    if len(restrictions) != 1 or guide._EXCLUSION.search(next(iter(restrictions))):
        return []
    restriction = next(iter(restrictions))
    required = editor._scope(restriction)
    extra = guide._qualifiers(restriction, '')
    seen = editor.words(guide._seen(source))
    peers = []
    for candidate in tickets:
        key = candidate['key']
        if (candidate['status'] != 'resolved' or candidate.get('excluded_resolution') or key in skip
                or key.partition('-')[0] != project):
            continue
        words = editor.words(guide._seen(candidate))
        if not _same_symptom(seen, words):
            continue
        opening = ' '.join(_opening(candidate))
        limits = editor._scope(opening)
        if not _applies(original, limits) or not _applies(required, limits):
            continue
        if not extra.issubset(s.casefold() for s in guide._terms(opening)):
            continue
        peers.append((-editor.overlap(seen, words)[0], key, candidate))
    return [peer for _, _, peer in sorted(peers, key=lambda row: row[:2])]


def _risks(text, peers):
    """Reuse the same bounded editor challenges as the approval check."""
    if not text or not peers:
        return set()
    rules = re.sub(r'(?im)^(?:instructions?|操作指引)\s*[:：]', 'Resolution:', text)
    cards = [kb.card('note', peer['title'] + ' · ' + e['field'], e['text'].partition(': ')[2],
                     peer['key'], 'Jira issue', e['line'], tickets=[peer['key']], basis='reported')
             for peer in peers for e in peer.get('evidence', [])
             if e.get('field') in {'Scope', 'Symptom', 'Root cause', 'Finding', 'Verification'}]
    if not cards:
        return set()
    try:
        report = editor.review(cards, rules)
    except ValueError:
        return None
    return {item['existing']['source'] for item in report['counterexamples']}


def _status(text, risks, peer, cause, check):
    if risks is None:
        return 'unknown'
    if peer['key'] in risks:
        return 'risk'
    if _norm(cause) in _EMPTY or _norm(check) in _EMPTY:
        return 'unknown'
    if not text:
        return 'missing'
    scope = guide._field(text, _SCOPE)
    opening = ' '.join(_opening(peer))
    if (not scope or guide._EXCLUSION.search(scope)
            or not _applies(editor._scope(scope), editor._scope(opening))
            or not guide._qualifiers(scope, text).issubset(s.casefold() for s in guide._terms(opening))):
        return 'unknown'
    checks = [m[2] for line in text.splitlines() if (m := guide._CHECK.fullmatch(line.strip().lstrip('-* ')))]
    if checks and not any(bool(guide._ZH.search(c)) == bool(guide._ZH.search(check)) for c in checks):
        return 'unknown'
    # An opposite instruction on a second line overrides even a literal match.
    if any(editor.disagreement(c, check, 'verification', 'verification') for c in checks):
        return 'risk'
    return 'match' if any(_norm(c) == _norm(check) for c in checks) else 'missing'


def _verdict(before, after):
    if after == 'risk':
        return 'risk'
    if 'unknown' in (before, after):
        return 'unknown'
    if before == after:
        return 'unchanged'
    if after == 'match':
        return 'gained'
    return 'lost' if before == 'match' else 'unknown'


def compare(draft, tickets, db=None):
    """Compare a selected reviewer draft to its previous edition against scoped cases."""
    peers = _peers(draft, tickets)
    sample = peers[:LIMIT]
    observed = {}
    if db is not None and db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='replay_intake'").fetchone():
        observed = dict(db.execute('SELECT key, fingerprint FROM replay_intake WHERE closed=1'))
    before, after = draft.get('before', ''), draft['text']
    old_risk, new_risk = _risks(before, sample), _risks(after, sample)
    counts = dict.fromkeys(('gained', 'lost', 'risk', 'unchanged', 'unknown'), 0)
    rows = []
    for peer in sample:
        causes = list(dict.fromkeys(_reported(peer, 'Root cause', 'Finding')))
        checks = list(dict.fromkeys(_reported(peer, 'Verification')))
        # A single diagnosis/check pair is required. Multi-step records need a reviewer.
        cause = causes[0] if len(causes) == 1 else ''
        check = checks[0] if len(checks) == 1 else ''
        old = _status(before, old_risk, peer, cause, check)
        new = _status(after, new_risk, peer, cause, check)
        verdict = _verdict(old, new)
        counts[verdict] += 1
        rows.append(dict(key=peer['key'], cause=cause, check=check, before=old, after=new, verdict=verdict,
                         observed=observed.get(peer['key']) == _fingerprint(peer)))
    return dict(key=draft['key'], rev=draft['rev'], total=len(peers), observed=sum(r['observed'] for r in rows),
                truncated=len(peers) > LIMIT, counts=counts, rows=rows)


def _question(cause, check):
    if editor._LATE.search(cause) and guide._RELEASE.search(check):
        return ('Was the affected item in the completed release for this date?',
                '当天已完成的发布清单中包含受影响的项目吗？')
    if editor._BUNDLED.search(cause) and guide._BUNDLE.search(check):
        return ('Does the parent amount already include this component?',
                '上级金额是否已经包含这个组件？')
    return ('What does this earlier check show on the current ticket?', '在当前工单上核查这项记录，结果是什么？')


_CHECK_VERB = re.compile(
    r'(?i)\b(?:check|confirm|compare|verify|inspect|validate|reconcile|review|match|trace|look)\b|核对|查看|检查|确认|验证|比对')


def _question_pool(prepared):
    # Prepared belongs to this snapshot and request only. Run the text checks
    # once, even if hundreds of open tickets are being presented together.
    if not hasattr(prepared, 'question_pool'):
        rows = defaultdict(list)
        for key, symptom, limits, cause, check, _ in prepared.cases:
            if (check and _CHECK_VERB.search(check) and not guide._DECISION.search(check)
                    and _norm(cause) not in _EMPTY and _norm(check) not in _EMPTY):
                rows[key.partition('-')[0]].append((key, symptom, limits, cause, check))
        prepared.question_pool = rows
    return prepared.question_pool


def next_question(ticket, prepared, by_key=None):
    """Prefer a short historical check that separates competing recorded causes."""
    if ticket['status'] != 'open':
        return None
    pool = _question_pool(prepared).get(ticket['key'].partition('-')[0], ())
    if len(pool) < 2:
        return None
    seen = editor.words(guide._seen(ticket))
    scope = editor._scope(guide._text(ticket))
    linked = {t['key'] for t in ticket.get('similar', [])}
    skip = {t['key'] for t in ticket.get('guidance', [])}
    candidates = {}
    for key, symptom, limits, cause, check in pool:
        if key in skip:
            continue
        if by_key is not None:
            earlier = by_key[key].get('updated')
            if not earlier or not ticket.get('created') or earlier >= ticket['created']:
                continue
        if not _same_symptom(seen, symptom) or not _applies(limits, scope):
            continue
        rank = (key not in linked, -editor.overlap(seen, symptom)[0], len(check), key)
        marker = _norm(cause)
        if marker not in candidates or rank < candidates[marker][0]:
            candidates[marker] = rank, key, cause, check
    if len(candidates) < 2:
        return None
    groups = defaultdict(list)
    for record in sorted(candidates.values()):
        groups[_norm(record[3])].append(record)
    if len(groups) < 2:
        return None
    # A half/half split separates the most pairs of distinct causes. No claim
    # is made about the true probability of observing either result.
    choice = min(groups, key=lambda k: (abs(2 * len(groups[k]) - len(candidates)), groups[k][0][0]))
    _, key, cause, check = groups[choice][0]
    en, zh = _question(cause, check)
    return dict(key=key, question=en, question_zh=zh, check=check, cause=cause,
                alternatives=[group[0][1] for k, group in groups.items() if k != choice][:3])
