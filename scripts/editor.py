"""Editor review for a proposed knowledge note.

Compares a draft note with an existing CaseRelay index and reports where it
belongs, what it repeats, what it appears to contradict, which conditions are
missing and the exact insertion to propose. Every cue is a word-level prompt
for a reviewer. Nothing here edits a wiki, approves a claim or decides which
of two statements is right. Standard library only.
"""
import argparse
import difflib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import contacts as people
import knowledge as kb
import similarity as sim
from sql_catalog import table_mentions

CAUSE = {'root cause', 'diagnosis', 'finding', '根因', '结论'}
FIX = {'workaround', 'resolution', 'fix', '处理方法', '修复'}
VERIFY = {'verification', 'next check', '验证'}
SYMPTOM = {'symptom', 'observation', '现象'}
LIMIT = {'exception', 'scope', 'limitation', '注意事项', '例外', '范围'}
LABELS = CAUSE | FIX | VERIFY | SYMPTOM | LIMIT
MAX_CLAIMS = 400

_WORD = re.compile(r"[a-z0-9]+(?:[_.:-][a-z0-9]+)*|[\u3400-\u9fff]+")
_VALUE_TOKEN = re.compile(r"[0-9][0-9:.,_-]*")
_STOP = kb.STOP | set(
    'be been being were its their there then so also but any all each per via up out over under '
    'into onto am he she they them his her you me my not no nor never'.split())
# A state such as "not found" describes what was seen. It is not a negated rule.
_STATE = re.compile(
    r"(?i)\b(?:not (?:found|shown|visible|returned|displayed|available|present|populated)|"
    r"no (?:price|cost|data|record|standalone|value))\b")
_NEGATED = re.compile(
    r"(?i)\b(?:not|never|cannot|can't|cant|won't|wont|doesn't|doesnt|don't|dont|didn't|didnt|"
    r"isn't|isnt|aren't|arent|wasn't|wasnt|weren't|werent|without|unable|no longer|neither|"
    r"fails? to|failed to)\b|不会|不能|不再|无法|无需|未能|不可|不要|并非|不是|不需要|不应|不得|不用")
_RULE = re.compile(
    r"(?i)\b(?:cut-?off|schedule[ds]?|every|always|must|should|threshold|limit|window|interval|"
    r"default|maximum|minimum|max|min|at least|at most|within|daily|weekly|hourly|runs?|until|"
    r"deadline|sla|retention|effective|valid(?:ity)?|rate|margin|before|after)\b|"
    r"截止|每天|每周|每小时|必须|上限|下限|阈值|默认|有效期")
_ACTION = re.compile(
    r"(?i)\b(?:refresh|re-?run|restart|delete|remove|update|resend|republish|re-?import|reload|"
    r"clear|reset|rollback|roll back|redeploy|recalculate|resubmit)\b|刷新|重跑|重启|删除|重新导入|重置|回滚")
_CONDITION = re.compile(
    r"(?i)\b(?:if|when|only|after|once|unless|provided|until|before|where)\b|如果|当|仅|之后|以后|除非|只有")
_CHECKED = re.compile(
    r"(?i)\b(?:verif\w+|confirm\w*|compare\w*|reproduc\w+|check(?:ed)? that|validated?)\b|验证|核对|确认|复现")
_FILE_NAME = re.compile(r"(?i)\.(?:txt|md|sql|html?|csv|json|py|js|zip|pdf|docx?|xlsx?|eml|png|jpe?g|log)$")
_VALUES = (
    ('time', re.compile(r"(?<![\d:.])(?:[01]?\d|2[0-3]):[0-5]\d(?![\d:])")),
    ('percentage', re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s?%")),
    ('duration', re.compile(
        r"(?i)(?<![\w.])(\d+(?:\.\d+)?)[ -]?(minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|"
        r"分钟|小时|天|周|个月|年)(?![a-z])")),
    ('amount', re.compile(r"(?i)(?:\b(?:USD|MYR|SGD|CNY|RMB|EUR)\s?|[$¥€£])\d[\d,]*(?:\.\d+)?")),
    ('object', re.compile(r"(?i)(?<![\w.])[a-z_][\w$]*\.[a-z_][\w$]*(?:\.[a-z_][\w$]*)?(?![\w.])")),
)
_UNIT = {'min': 'minute', 'mins': 'minute', 'minutes': 'minute', 'hr': 'hour', 'hrs': 'hour',
         'hours': 'hour', 'days': 'day', 'weeks': 'week', 'months': 'month', 'years': 'year',
         '分钟': 'minute', '小时': 'hour', '天': 'day', '周': 'week', '个月': 'month', '年': 'year'}
_LIST_ITEM = re.compile(r"^(\s*)([-*•]|\d+[.)])\s+")


def stem(word):
    """Fold common English endings so that release, released and releases compare equal."""
    if not word.isalpha() or not word.isascii() or len(word) < 5:
        return word
    for ending, swap in (('ies', 'y'), ('ied', 'y'), ('ing', ''), ('ed', ''), ('es', ''), ('s', '')):
        if word.endswith(ending) and len(word) - len(ending) >= 4 and not (ending == 's' and word.endswith('ss')):
            word = word[:-len(ending)] + swap
            break
    return word[:-1] if word.endswith('e') and len(word) > 4 else word


_OPPOSITES = [tuple(map(stem, pair.split('/'))) for pair in (
    'before/after enable/disable include/exclude increase/decrease allow/block allow/deny '
    'require/optional mandatory/optional higher/lower above/below earlier/later open/close '
    'present/missing start/stop add/remove upstream/downstream gross/net inclusive/exclusive').split()]
_HEAVY = {stem(w) for w in sim._MECHANISM}
_MEDIUM = {stem(w) for w in sim._TOPIC | sim._SYMPTOM}
_SEEN = {stem(w) for w in sim._SYMPTOM}


def _plain(text):
    s = unicodedata.normalize('NFKC', text or '')
    s = sim._CHINESE.sub(lambda m: ' ' + sim._ZH[m[0]] + ' ', s).lower()
    s = re.sub(r"\bcut[ -]off\b", 'cutoff', s)
    return _STATE.sub(' missing ', s)


def terms(text):
    """Map each comparison term to the wording it came from. Values are compared separately."""
    found = {}
    for raw in _WORD.findall(_plain(text)):
        if '\u3400' <= raw[0] <= '\u9fff':
            for piece in ([raw] if len(raw) == 1 else [raw[i:i + 2] for i in range(len(raw) - 1)]):
                found.setdefault(piece, piece)
            continue
        word = sim._EQUIV.get(raw, raw)
        if word in _STOP or len(word) < 2 or _VALUE_TOKEN.fullmatch(word) or _NEGATED.fullmatch(word):
            continue
        found.setdefault(stem(word), raw)
    return found


def words(text):
    return set(terms(text))


def weight(term):
    if term in _HEAVY:
        return 4
    if '.' in term or '_' in term or any(c.isdigit() for c in term):
        return 5
    return 2 if term in _MEDIUM else 1


def negated(text):
    return bool(_NEGATED.search(_plain(text)))


def values(text):
    """Typed values a rule can disagree on. Dates are left out: incidents differ by date."""
    s = unicodedata.normalize('NFKC', text or '')
    found = defaultdict(set)
    for kind, pattern in _VALUES:
        for match in pattern.finditer(s):
            token = match.group()
            if kind == 'time':
                hour, minute = token.split(':')
                token = f'{int(hour):02d}:{minute}'
            elif kind == 'percentage':
                token = f'{float(token.rstrip("% ")):g}%'
            elif kind == 'duration':
                unit, amount = match.group(2).lower(), float(match.group(1))
                token = f'{amount:g} {_UNIT.get(unit, unit)}' + ('' if amount == 1 else 's')
            elif kind == 'amount':
                token = re.sub(r'[\s,]', '', token).upper()
            elif kind == 'object':
                if _FILE_NAME.search(token) or token.lower() in ('e.g', 'i.e'):
                    continue
                token = token.lower()
            found[kind].add(token)
    return found


def overlap(a, b):
    shared = a & b
    if not a or not b:
        return 0.0, 0.0, shared
    return len(shared) / len(a | b), len(shared) / min(len(a), len(b)), shared


def tier(a, b):
    """same: near wording. close: comparable enough to disagree. related: same topic."""
    jaccard, contained, shared = overlap(a, b)
    heavy = sum(1 for t in shared if weight(t) >= 4)
    if jaccard >= 0.7 or (contained >= 0.85 and min(len(a), len(b)) >= 4):
        return 'same', jaccard
    if jaccard >= 0.5 or (contained >= 0.7 and len(shared) >= 3) or (heavy >= 2 and jaccard >= 0.35):
        return 'close', jaccard
    if jaccard >= 0.25 or (heavy >= 1 and len(shared) >= 2):
        return 'related', jaccard
    return '', jaccard


def disagreement(new, old, new_label='', old_label=''):
    """Return word-level reasons two comparable statements may conflict."""
    a, b = terms(new), terms(old)
    level, _ = tier(set(a), set(b))
    if level not in ('same', 'close'):
        return []
    reasons = []
    # What one incident showed at 09:00 does not contradict another incident at 14:00.
    observed = new_label in SYMPTOM or old_label in SYMPTOM
    rule = new_label or old_label or _RULE.search(new) or _RULE.search(old)
    if rule and not observed:
        mine, theirs = values(new), values(old)
        for kind in sorted(mine.keys() & theirs.keys()):
            if not mine[kind] & theirs[kind]:
                reasons.append(dict(type='different value', detail=(
                    f'{kind}: proposed {", ".join(sorted(mine[kind]))}, '
                    f'existing {", ".join(sorted(theirs[kind]))}')))
    for left, right in _OPPOSITES:
        for x, y in ((left, right), (right, left)):
            if x in a and y in b and x not in b and y not in a:
                reasons.append(dict(type='opposite term',
                                    detail=f'proposed "{a[x]}", existing "{b[y]}"'))
    if negated(new) != negated(old) and overlap(set(a), set(b))[0] >= 0.5:
        reasons.append(dict(type='opposite statement',
                            detail='one statement is negated and the other is not'))
    return reasons


def _label(card):
    """The field a note line was filed under, if it is one of the recognised fields."""
    label = card['title'].rpartition(' · ')[2].strip().lower()
    return label if ' · ' in card['title'] and label in LABELS else ''


def _subject(card):
    return card['title'].rpartition(' · ')[0] if _label(card) else card['title']


def ref(card):
    """A pointer a reader can follow. No interpretation."""
    section = card.get('path', '')
    if _label(card) and ' · ' in section:
        section = section.rpartition(' · ')[0]
    pointer = dict(record=card['id'], title=card['title'], source=card['source'], line=card['line'],
                   date=card['date'], section=section)
    if card['part'] != 'file':
        pointer['part'] = card['part']
    return pointer


def _sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?。！？;；])\s+', text) if s.strip()]


def read_note(text, name=''):
    """Split a draft into claims. Lines that look like secrets or links are never echoed."""
    lines = text.splitlines()
    title = day = ''
    if lines and lines[0].startswith('Title:') and not kb.SKIP.search(lines[0]):
        title = kb.scrub(lines[0][6:], 110)
    if len(lines) > 1 and re.fullmatch(r'Date:\s*\d{4}-\d{2}-\d{2}', lines[1].strip()):
        day = lines[1].split(':', 1)[1].strip()
    owners = {p['line']: p for p in people.contacts(text)}
    claims, withheld, tables = [], 0, []
    for number, raw in enumerate(lines, 1):
        line = _LIST_ITEM.sub('', raw.strip())
        if not line or (number <= 2 and re.match(r'(?i)^(?:title|date)\s*[:：]', line)):
            continue
        if kb.SKIP.search(line) or len(line) > 1500:
            withheld += 1
            continue
        named = table_mentions(line)
        if named or kb.DB.match(line):
            tables.extend(named)
            continue
        if number in owners:
            claims.append(dict(line=number, label='contact', text=kb.scrub(line, 420), write=kb.scrub(line, 420)))
            continue
        field = kb.ATTR.fullmatch(line)
        label = field[1].lower() if field else ''
        for sentence in _sentences(field[2] if field else line):
            if len(words(sentence)) >= 2:
                sentence = kb.scrub(sentence, 420)
                claims.append(dict(line=number, label=label, text=sentence,
                                   write=(field[1].strip() + ': ' if field else '') + sentence))
    tickets = kb.uniq(t.upper() for t in kb.CASE.findall(name + ' ' + text))
    return dict(title=title, date=day, claims=claims, withheld=withheld, tables=kb.uniq(tables),
                owners=list(owners.values()), tickets=tickets, text=text)


def _statements(cards):
    for card in cards:
        if card['kind'] == 'query' or card['title'] in ('Table reference', 'Database reference'):
            continue
        if card['kind'] == 'contact':
            yield card, 'contact', card['summary']
            continue
        for piece in _sentences(card['summary']):
            yield card, _label(card), piece


def _squash(text):
    return ' '.join(text.split()).casefold().rstrip('.。!！;； ')


def _rank(cards, note_terms, limit):
    """Lexical shortlist of related records with the shared wording that explains each hit."""
    documents = []
    for card in cards:
        text = ' '.join([card['title'], card['summary'], card.get('system', ''), card.get('scope', '')]
                        + card['tables'])
        documents.append((card, words(text)))
    frequency = Counter(t for _, found in documents for t in found)
    total = len(documents)
    ranked = []
    for card, found in documents:
        shared = found & set(note_terms)
        if len(shared) < 2 and not any(weight(t) >= 4 for t in shared):
            continue
        score = sum(weight(t) * math.log(1 + (total + 1) / (1 + frequency[t])) for t in shared)
        ranked.append((score, card['date'], card['id'], card,
                       [note_terms[t] for t in sorted(shared, key=lambda t: (-weight(t), t))[:8]]))
    ranked.sort(key=lambda row: row[:3], reverse=True)
    floor = ranked[0][0] * 0.4 if ranked else 0
    return [(card, shared, round(score, 2)) for score, _, _, card, shared in ranked[:limit] if score >= floor]


def _owners(note, cards):
    """Compare named assignments in the draft with explicit assignments on record."""
    repeats, conflicts, withdrawals, beside = [], [], [], {}
    leaving = {(p['role'], p['scope'].casefold(), p['system'].casefold(), p['name'].casefold())
               for p in note['owners'] if p['basis'] == 'former'}
    for mine in note['owners']:
        slot = (mine['role'], mine['scope'].casefold(), mine['system'].casefold())
        same_slot = [c for c in cards if c['kind'] == 'contact'
                     and (c.get('role'), c['scope'].casefold(), c['system'].casefold()) == slot]
        who = mine['name'].casefold()
        claim = kb.scrub(mine['evidence'])
        if same_slot:
            beside[mine['line']] = same_slot[0]['summary']
        if mine['basis'] == 'former':
            withdrawals.extend(
                dict(line=mine['line'], claim=claim, existing=ref(c)) for c in same_slot
                if c.get('name', '').casefold() == who and c.get('basis') != 'former')
            continue
        for card in same_slot:
            current = card.get('basis') == 'explicit' and not card.get('warning', '').startswith('Historical role')
            if card.get('name', '').casefold() == who:
                repeats.append(dict(line=mine['line'], claim=claim, match='same assignment', existing=ref(card)))
            elif current and mine['basis'] == 'explicit' and slot + (card.get('name', '').casefold(),) not in leaving:
                conflicts.append(dict(
                    line=mine['line'], claim=claim, type='different owner',
                    detail=f'proposed {mine["name"]}, on record {card["name"]} for the same role, system and scope',
                    existing_text=card['summary'], existing=ref(card)))
    return repeats, conflicts, withdrawals, beside


def _other_causes(note, cards, settled):
    """Earlier cases with a similar symptom and a different recorded cause."""
    causes = [c for c in note['claims'] if c['label'] in CAUSE and (c['line'], c['text']) not in settled]
    seen = words(' '.join([note['title']] + [c['text'] for c in note['claims'] if c['label'] in SYMPTOM]))
    if not causes or not seen:
        return []
    by_source = defaultdict(list)
    for card in cards:
        if card['kind'] == 'note':
            by_source[card['source']].append(card)
    found = []
    for group in by_source.values():
        theirs = [c for c in group if _label(c) in CAUSE]
        if not theirs:
            continue
        symptom = words(' '.join([_subject(group[0])] + [c['summary'] for c in group if _label(c) in SYMPTOM]))
        jaccard, contained, shared = overlap(seen, symptom)
        if not (jaccard >= 0.35 or (contained >= 0.6 and len(shared) >= 3)):
            continue
        checks = [c for c in group if _label(c) in VERIFY]
        for mine in causes:
            wording = words(mine['text'])
            best = max(theirs, key=lambda c: (overlap(wording, words(c['summary']))[0], c['id']))
            if any(tier(wording, words(piece))[0] == 'same' for c in theirs for piece in _sentences(c['summary'])):
                continue
            found.append(dict(line=mine['line'], claim=mine['text'], existing_cause=best['summary'],
                              existing=ref(best), existing_check=checks[0]['summary'] if checks else '',
                              check=ref(checks[0]) if checks else None,
                              same_ticket=bool(set(note['tickets']) & set(best['tickets']))))
    return found


def _missing(note, related, cards, competing):
    text = note['text']
    labels = {c['label'] for c in note['claims']}
    claims = ' '.join(c['text'] for c in note['claims'])
    has_cause = bool(labels & CAUSE) or any(rx.search(claims) for key, rx in kb.CUES if key == 'finding')
    has_fix = bool(labels & FIX) or bool(_ACTION.search(claims))
    gaps = []

    def gap(what, why, see=None):
        gaps.append(dict(what=what, why=why, see=see))

    top = related[0][2] if related else 0
    sources = {card['source'] for card, _, score in related if score >= top * 0.5}
    near = [card for card in cards if card['source'] in sources]
    if (has_cause or has_fix) and not (labels & VERIFY or _CHECKED.search(claims)):
        checks = [c for c in near if c['kind'] == 'note' and _label(c) in VERIFY]
        gap('verification', 'The note states a cause or a fix and no way to confirm it.'
            + (f' Existing check on this topic: "{checks[0]["summary"]}"' if checks else ''),
            ref(checks[0]) if checks else None)
    for item in ([] if labels & VERIFY else competing):
        gap('distinguishing check',
            f'An earlier case with a similar symptom records a different cause: "{item["existing_cause"]}" '
            'State the observation that tells the two apart.', item['check'] or item['existing'])
    markets = set(sim._MARKET.findall(text)) | {m for m in people._SCOPE.findall(text) if m}
    known = sorted({m for c in near for m in sim._MARKET.findall(' '.join([c['summary'], c['scope']]))})
    if not markets and known:
        gap('scope', 'Related records are scoped to ' + ', '.join(known[:6])
            + '. State the market, or say that the note applies to all of them.')
    systems = sorted({c['system'] for c in near if c['system']})
    if not kb.SYS.search(text) and systems:
        gap('system', 'Name the system. Related records refer to ' + ', '.join(systems[:4]) + '.')
    described = labels & SYMPTOM or note['title'] or words(claims) & _SEEN
    if (has_cause or has_fix) and not described:
        gap('symptom', 'Say what the user sees, so that the next reader can recognise the case.')
    if not note['tickets']:
        gap('source', 'No ticket key or source reference. Cite where this was observed.')
    if not (note['date'] or re.search(r'\b\d{4}-\d{2}-\d{2}\b', text)):
        gap('date', 'No date. Rules and owners change, so record when this was observed.')
    for claim in note['claims']:
        if (claim['label'] not in SYMPTOM | {'contact'} and _ACTION.search(claim['text'])
                and not _CONDITION.search(claim['text']) and not labels & VERIFY):
            gap('precondition', f'Line {claim["line"]} gives an action with no condition for when it applies.')
            break
    limits = [c for c in near if c['kind'] == 'note' and _label(c) in LIMIT]
    for card in limits[:3]:
        gap('exception', f'An existing limit may apply: "{card["summary"]}"', ref(card))
    return gaps


def _place(note, related, system):
    notes = [(card, score) for card, _, score in related if card['kind'] == 'note']
    if not notes:
        topic = note['title'] or (note['claims'][0]['text'][:80] if note['claims'] else 'New topic')
        return dict(section=' / '.join([system or 'Unassigned', 'Investigations', topic]), new_section=True,
                    anchor=None, why='No related record met the threshold. This looks like a new topic.')
    totals = Counter()
    for card, score in notes:
        totals[ref(card)['section']] += score
    section = max(totals, key=lambda s: (totals[s], s))
    anchor = next(card for card, _ in notes if ref(card)['section'] == section)
    return dict(section=section, new_section=False, anchor=ref(anchor), anchor_text=anchor['summary'],
                why='The closest existing records are filed here.')


def _patch(page, name, place, items):
    """Unified diff that inserts the accepted lines. The page itself is never written.

    Each line goes after the statement it is closest to, at the end of that list.
    Lines with no statement of their own follow the note's anchor, then the
    matching heading, then a new heading at the end of the page.
    """
    old = page.splitlines()

    def statement(text):
        wanted = words(text or '')
        score, position = max(((overlap(wanted, words(line))[0], -n) for n, line in enumerate(old)),
                              default=(0, 0))
        return -position if wanted and score >= 0.5 else None

    default, basis = statement(place.get('anchor_text')), 'existing statement'
    if default is None:
        topic = words(place['section'].rpartition(' / ')[2])
        heads = []
        for n, text in enumerate(old):
            if text.lstrip().startswith('#'):
                jaccard, _, shared = overlap(topic, words(text))
                heads.append((len(shared), jaccard, -n))
        shared, jaccard, position = max(heads, default=(0, 0, 0))
        if shared >= 2 or jaccard >= 0.5:
            start = -position
            depth = len(old[start].lstrip()) - len(old[start].lstrip().lstrip('#'))
            stop = len(old)
            for n in range(start + 1, len(old)):
                line = old[n].lstrip()
                if line.startswith('#') and len(line) - len(line.lstrip('#')) <= depth:
                    stop = n
                    break
            while stop - 1 > start and not old[stop - 1].strip():
                stop -= 1
            default, basis = stop - 1, 'section heading'
    placed, tail = defaultdict(list), []
    for text, own in items:
        target = statement(own) if own else None
        if target is None:
            target = default
        if target is None:
            tail.append(text)
            continue
        item = _LIST_ITEM.match(old[target])
        prefix = item.group(1) + (item.group(2) if item.group(2) in '-*•' else '-') + ' ' if item else ''
        while item and target + 1 < len(old):
            following = _LIST_ITEM.match(old[target + 1])
            if not (following and following.group(1) == item.group(1)):
                break
            target += 1
        placed[target].append(prefix + text)
    new = []
    for n, line in enumerate(old):
        new.append(line)
        new.extend(placed.get(n, []))
    if tail:
        head = place['section'].rpartition(' / ')[2]
        new += ([''] if new and new[-1].strip() else []) + ['## ' + head, ''] + ['- ' + t for t in tail]
    diff, withheld = [], 0
    for line in difflib.unified_diff(old, new, name, name + ' (proposed)', lineterm='', n=2):
        if line.startswith(' ') and kb.SKIP.search(line):
            line, withheld = ' [line withheld]', withheld + 1
        diff.append(line)
    return dict(page=name, after_lines=sorted(n + 1 for n in placed), new_heading=bool(tail),
                basis=basis if default is not None else 'end of page', withheld_context=withheld,
                diff='\n'.join(diff))


def review(cards, text, name='', page=None, page_name='', limit=5):
    """Assemble the editor report for one draft note."""
    note = read_note(text, name)
    if not note['claims'] and not note['tables']:
        raise ValueError('The note has no reviewable statement.')
    if len(note['claims']) > MAX_CLAIMS:
        raise ValueError(f'The note has more than {MAX_CLAIMS} statements. Split it by topic and review each part.')
    note_terms = terms(' '.join([note['title']] + [c['text'] for c in note['claims']]))
    related = _rank(cards, note_terms, max(limit, 8))
    existing = [(card, label, piece, words(piece)) for card, label, piece in _statements(cards)]
    whole = {_squash(card['summary']): card for card in cards if card['kind'] != 'query'}
    repeats, conflicts, fresh, on_record = [], [], [], []
    owner_repeats, owner_conflicts, withdrawals, beside = _owners(note, cards)
    settled = {r['line'] for r in owner_repeats} | {c['line'] for c in owner_conflicts}
    for claim in note['claims']:
        if claim['label'] == 'contact':
            if claim['line'] not in settled:
                fresh.append(claim)
            continue
        key = _squash(claim['text'])
        exact = whole.get(key) or next((card for card, _, piece, _ in existing if _squash(piece) == key), None)
        mine = words(claim['text'])
        clashes, twin, nearest = [], None, None
        for card, label, piece, theirs in existing:
            if label == 'contact':
                continue
            level, score = tier(mine, theirs)
            if not level:
                continue
            reasons = disagreement(claim['text'], piece, claim['label'], label) if level != 'related' else []
            if reasons:
                clashes.append((score, card['id'], card, piece, reasons))
            elif level == 'same' and (twin is None or score > twin[0]):
                twin = (score, card, piece)
            if nearest is None or score > nearest[0]:
                nearest = (score, card)
        found = [dict(line=claim['line'], claim=claim['text'], type=reason['type'], detail=reason['detail'],
                      existing_text=piece, existing=ref(card))
                 for _, _, card, piece, reasons in sorted(clashes, key=lambda c: c[:2], reverse=True)[:3]
                 for reason in reasons]
        if exact or twin:
            # The note repeats one record. Another record that disagrees is the index's own conflict.
            repeats.append(dict(line=claim['line'], claim=claim['text'], match='same wording', existing=ref(exact))
                           if exact else
                           dict(line=claim['line'], claim=claim['text'], match='near wording',
                                existing_text=twin[2], existing=ref(twin[1])))
            on_record.extend(found)
        elif found:
            conflicts.extend(found)
        else:
            fresh.append(dict(claim, nearest=ref(nearest[1]) if nearest else None))
    repeats.extend(owner_repeats)
    conflicts.extend(owner_conflicts)
    competing = []
    for item in _other_causes(note, cards, {(r['line'], r['claim']) for r in repeats}):
        if not item.pop('same_ticket'):
            competing.append(item)
        elif not any(c['line'] == item['line'] for c in conflicts):
            conflicts.append(dict(line=item['line'], claim=item['claim'], type='different cause on the same ticket',
                                  detail='this ticket already records another cause',
                                  existing_text=item['existing_cause'], existing=item['existing']))
    held = {c['line'] for c in conflicts}
    systems = kb.uniq(s.upper() for s in kb.SYS.findall(note['title'] + ' ' + text))
    place = _place(note, related, systems[0] if len(systems) == 1 else '')
    known = {t for card in cards for t in card['tables']}
    cite = ', '.join(filter(None, [', '.join(note['tickets'][:3]), note['date']]))
    items = list(dict.fromkeys((c['write'] + (f' [{cite}]' if cite else ''), beside.get(c['line']))
                               for c in fresh if c['line'] not in held))
    insert = [text for text, _ in items]
    if conflicts:
        verdict = 'hold'
    elif not insert:
        verdict = 'duplicate'
    else:
        verdict = 'add' if place['new_section'] else 'merge'
    edit = dict(action={'hold': 'resolve the contradictions first', 'duplicate': 'no edit needed',
                        'add': 'add a new section', 'merge': 'insert into the existing section'}[verdict],
                section=place['section'], after=place['anchor'], insert=insert,
                drop_lines=sorted({r['line'] for r in repeats}), hold_lines=sorted(held))
    if page is not None and insert:
        edit['patch'] = _patch(page, page_name or 'page.md', place, items)
    place.pop('anchor_text', None)
    gaps = _missing(note, related, cards, competing)
    return dict(
        verdict=verdict,
        counts=dict(duplicates=len(repeats), contradictions=len(conflicts), other_causes=len(competing),
                    missing=len(gaps), new=len(fresh), on_record_conflicts=len(on_record)),
        placement=place, duplicates=repeats, contradictions=conflicts, on_record_conflicts=on_record,
        other_causes=[{k: v for k, v in item.items() if k != 'check'} for item in competing],
        withdrawals=withdrawals, missing=gaps,
        new=[dict(line=c['line'], claim=c['text'], nearest=c.get('nearest')) for c in fresh],
        tables=dict(known=[t for t in note['tables'] if t in known],
                    new=[t for t in note['tables'] if t not in known]),
        related=[dict(ref(card), shared=shared, score=score) for card, shared, score in related[:limit]],
        edit=edit, withheld_lines=note['withheld'],
        note='Word-level cues for a reviewer. Confirm each one against its source before changing the page.')


def _read(path, limit=kb.MAX):
    if str(path) == '-':
        data = sys.stdin.buffer.read(limit + 1)
        if len(data) > limit:
            raise ValueError('Text exceeds 8 MiB.')
        return data.decode('utf-8-sig'), ''
    return kb.read_text_source(path, ('.txt', '.md')), path.name


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('index', type=Path, help='CaseRelay index (.html)')
    parser.add_argument('note', type=Path, help='draft note (.txt or .md), or - to read standard input')
    parser.add_argument('--wiki', type=Path, help='current page (.md or .txt) to draft a patch against')
    parser.add_argument('--limit', type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    try:
        cards = kb.load_index(args.index)
        text, name = _read(args.note)
        page = page_name = None
        if args.wiki:
            page, page_name = kb.read_text_source(args.wiki, ('.md', '.txt')), args.wiki.name
        report = review(cards, text, name, page, page_name, args.limit)
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (ValueError, OSError, UnicodeError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
