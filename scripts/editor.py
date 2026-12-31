"""Advisory review of a proposed knowledge note.

Compares a draft note with an existing CaseRelay index and reports where it
belongs, what it repeats, what it appears to contradict, which conditions are
missing and the exact edit to propose. Every cue is a prompt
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
from datetime import date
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
    r"(?i)\b(?:if|when|whenever|only|after|once|unless|provided|until|before|where)\b|如果|当|仅|之后|以后|除非|只有")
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

# Market and environment are constraints, not evidence that two claims agree.
# Do not assume that an unspecified scope, a region and a country are disjoint.
_MARKET_NAMES = {
    'malaysia': 'MY', 'singapore': 'SG', 'india': 'IN', 'china': 'CN',
    'japan': 'JP', 'australia': 'AU', 'uk': 'GB', '日本': 'JP', '中国': 'CN',
}
_ENV_NAMES = {'production': 'prod', '生产环境': 'prod', '测试环境': 'test',
              '开发环境': 'dev', '验收环境': 'uat'}
_ENV_WORD = re.compile(r'(?i)(?<![a-z0-9])(?:production|prod|uat|sit|dev|staging)(?![a-z0-9])'
                       r'|生产环境|测试环境|开发环境|验收环境')


def _scope(text):
    text = sim._KEY.sub(' ', unicodedata.normalize('NFKC', text))
    text = sim._CHINESE.sub(lambda m: ' ' + sim._ZH[m[0]] + ' ', text)
    markets = {_MARKET_NAMES.get(s.casefold(), s) for s in
               sim._MARKET.findall(text) + people._SCOPE.findall(text)}
    return {
        'market': {m for m in markets if len(m) == 2 and m != 'NA'},
        'organization': {m for m in markets if re.fullmatch('[A-Z]{2}[0-9]{2}', m)},
        'system': {s.upper() for s in kb.SYS.findall(text)},
        'environment': {_ENV_NAMES.get(s.casefold(), s.casefold()) for s in _ENV_WORD.findall(text)},
    }


def _context(text, defaults):
    # Specific qualifiers on a claim take precedence over the enclosing topic.
    local = _scope(text)
    return {k: vals or defaults[k] for k, vals in local.items()}


def _apart(mine, theirs):
    return {k: dict(proposed=sorted(vals), existing=sorted(theirs[k]))
            for k, vals in mine.items() if vals and theirs[k] and vals.isdisjoint(theirs[k])}


def _source_scopes(cards):
    contexts = defaultdict(list)
    for card in cards:
        if card['kind'] != 'query':
            contexts[card['source']].extend([card['title'], card['system'], card['scope']])
            if (_label(card) in LIMIT | SYMPTOM | VERIFY or card['kind'] == 'contact'
                    or (card.get('origin') == 'Jira' and not card['line'])):
                contexts[card['source']].append(card['summary'])
    return {key: _scope(' '.join(lines)) for key, lines in contexts.items()}


# These patterns describe a single operational risk and give it a specific explanation.
# Every domain gets the general checks for values, polarity, ownership and missing conditions,
# and the check further down that holds a rule against the causes recorded for its symptom.
_PRICE_ACTION = re.compile(
    r'(?i)\b(?:request|obtain|add|enter|apply|charge|bill|quote|raise|submit|create|seek|ask for)\w*\s+'
    r'(?:(?:a|an|the|new|another|individual|extra|separate|standalone|component|additional|fresh|replacement)\s+){0,5}'
    r'(?:price|cost|charge|fee|pricing)\b|'
    r'\b(?:separate|standalone|additional|extra)\s+(?:price|cost|charge|fee)\s+'
    r'(?:is (?:always )?(?:required|necessary|mandatory)|must be|should be)\b|'
    r'\b(?:price|charge|bill)\b.{0,28}\bseparately\b|'
    r'(?:申请|要求|另行|单独|另外|补录|补报|新增|收取|补填).{0,9}(?:报价|价格|定价|成本|补价|补录|收费|计费)|补价')
_NO_CHARGE = re.compile(
    r"(?i)\b(?:do not|don't|never|must not|should not|cannot|avoid)\s+(?:\w+\s+)?$|"
    r'(?:不应|不要|无需|不得|禁止|不能|不必|避免)(?:再|额外)?$')
_BUNDLED = re.compile(
    r'(?i)\b(?:bundled?|rolled up|included|incorporated|consolidated|absorbed|covered)\b.{0,58}'
    r'\b(?:parent|assembly|another part|kit|package|bom)\b|'
    r'\b(?:parent|assembly|kit|package)\b.{0,40}\b(?:includes?|covers?|absorbs?|contains?)\b|'
    r'(?:合并|包含|计入|并入|归入).{0,16}(?:上级|父件|父项|母件|套件)|(?:上级|父件|父项|套件).{0,12}(?:包含|计入|包括)')
_LATE = re.compile(
    r'(?i)\b(?:after|past|late|missed)\b.{0,36}\b(?:release|cutoff|cut-off|deadline)\b|'
    r'错过.{0,10}(?:截止|发布|批次)|(?:导入|到达).{0,12}(?:晚于|超过).{0,12}(?:截止|发布)')
_EXCLUDE_BUNDLE = re.compile(
    r'(?i)\b(?:exclud\w*|rul\w* out|without|not|no|neither|isn.t|doesn.t)\b.{0,24}'
    r'\b(?:bundl\w*|includ\w*|cover\w*|roll\w* up|consolidat\w*|parent cost|parent pricing)\b|'
    r'\bunless\b.{0,36}\b(?:bundl\w*|includ\w*)\b|'
    r'(?:排除|未|没有|不|并非).{0,12}(?:合并|并入|计入|包含|打包|捆绑|上级成本)')
_CONFIRM_RELEASE = re.compile(
    r'(?i)\b(?:confirm\w*|verif\w*|reconcil\w*)\b.{0,38}\b(?:release\w*|publication|delivery|published)\b|'
    r'\b(?:release|delivery)\b.{0,26}\b(?:confirmed|verified|complete[ds]?|includes?|published|successful)\b|'
    r'(?:已|确认|核实|核对|验证).{0,12}(?:发布|下发|批次)|(?:发布|下发|批次).{0,10}(?:已完成|已包含|已确认)')
_GUARDED = re.compile(
    r'(?i)\b(?:only (?:after|if|once|when|where)|if|once|after|provided|unless)\b|'
    r'仅在|只有|确认后|之后|以后|才(?:能|可|申请|补|单独)|方可')
_BYPASS = re.compile(
    r'(?i)\bor\b|\b(?:regardless|even (?:when|if)|without (?:confirm|verif|exclud)|in spite of|despite)\w*|'
    r'\b(?:not|cannot|never|no need to)\s+(?:exclud\w*|rul\w* out|confirm\w*|verif\w*)\b|'
    r'\b(?:no|failed|missed|unsuccessful|incomplete)\s+release\b|\brelease\s+(?:failed|missed|is not)\b|'
    r'无需核实|无论|即使|不管|哪怕|不必确认|未排除|未确认|未核实|未发布|发布失败|或')


def _pricing_action(claim):
    if claim['label'] in SYMPTOM | CAUSE | VERIFY | {'contact'}:
        return False
    return any(not _NO_CHARGE.search(claim['text'][:m.start()])
               for m in _PRICE_ACTION.finditer(claim['text']))


def _counterexamples(note, cards, scope, contexts):
    """Challenge a general rule with documented exceptions, never an assumed cause.

    A verification elsewhere in a note does not constrain an unconditional
    instruction. The qualification must travel with the actionable sentence.
    """
    actions = [c for c in note['claims'] if _pricing_action(c)]
    if not actions:
        return [], []
    examples = [
        (_BUNDLED, _EXCLUDE_BUNDLE, 'parent mapping',
         'Confirm that the parent does not already include the cost. A separate charge could count it twice.'),
        (_LATE, _CONFIRM_RELEASE, 'release inclusion',
         'First confirm that the component was in the completed release. A late import may explain the gap.'),
    ]
    # Prefer an explicit finding with a line number over a whole Jira issue.
    evidence_cards = [c for c in cards if _label(c) in CAUSE]
    evidence_cards.extend(c for c in cards if c.get('origin') == 'Jira' and not c['line'])
    failed, satisfied = [], []
    for claim in actions:
        text = claim['text']
        local = _context(text, scope)
        guarded = _GUARDED.search(text) and not _BYPASS.search(text)
        for evidence, condition, check, why in examples:
            for card in evidence_cards:
                summary = card['summary']
                if not evidence.search(summary) or negated(summary):
                    continue
                if not re.search(r'(?i)\b(?:cost|price|quote|component|pricing)\b|成本|价格|报价|组件',
                                 card['title'] + ' ' + summary):
                    continue
                if _apart(local, _context(summary, contexts[card['source']])):
                    continue
                item = dict(line=claim['line'], claim=text, check=check, existing=ref(card),
                            existing_text=summary, why=why)
                (satisfied if guarded and condition.search(text) else failed).append(item)
                break
    return failed, satisfied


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
    if _apart(_scope(new), _scope(old)):
        return []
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
    warning = LIMIT - {'scope', '范围'}
    if (negated(new) != negated(old) and overlap(set(a), set(b))[0] >= 0.5
            and (new_label in warning) == (old_label in warning)):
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
    elif len(dates := set(re.findall(r'(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)', text))) == 1:
        day = dates.pop()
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
            if len(sentence) > 360:
                # Never turn a truncated condition into a proposed instruction.
                withheld += 1
                break
            if (len(words(sentence)) >= 2 or _ACTION.search(sentence)
                    or (label in LIMIT and any(_scope(sentence).values()))):
                sentence = kb.scrub(sentence)
                claims.append(dict(line=number, label=label, text=sentence,
                                   write=(field[1].strip() + ': ' if field else '') + sentence))
    tickets = kb.uniq(t.upper() for t in kb.CASE.findall(name + ' ' + text))
    return dict(title=title, date=day, claims=claims, withheld=withheld, tables=kb.uniq(tables),
                owners=list(owners.values()), tickets=tickets, text=text,
                identity={t.upper() for t in kb.CASE.findall(name)})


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
        score = sum(weight(t) * math.log(1 + (total + 1) / (1 + frequency[t])) for t in sorted(shared))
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
                dict(line=mine['line'], claim=claim, existing=ref(c), existing_text=c['summary'], name=c['name'])
                for c in same_slot if c.get('name', '').casefold() == who and c.get('basis') == 'explicit')
            repeats.extend(dict(line=mine['line'], claim=claim, match='same withdrawal', existing=ref(c))
                           for c in same_slot if c.get('name', '').casefold() == who and c.get('basis') == 'former')
            continue
        for card in same_slot:
            current = card.get('basis') == 'explicit' and not card.get('warning', '').startswith('Historical role')
            if card.get('name', '').casefold() == who and (
                    current or mine['basis'] == card.get('basis') != 'explicit'):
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
                              same_ticket=bool(note['identity'] & set(best['tickets']))))
    return found


# ---- One rule, several recorded causes ---------------------------------------
# The patterns near the top of this file explain one known risk in detail. The check
# below needs no patterns for a domain. Its counterexamples are the cases on record.
# Only words that say when a rule applies. "Reset each order" and "remove any stale entry" do not.
_UNIVERSAL = re.compile(
    r"(?i)\b(?:always|whenever|every time|each time|any time|anytime|in all cases|in every case|"
    r"without exception)\b|一律|凡是|每当|每次|总是|任何情况|所有情况|只要|均需|务必")
_REGARDLESS = re.compile(
    r"(?i)\b(?:regardless(?: of)?|irrespective(?: of)?|no matter|whether or not|in any case|"
    r"even (?:if|when|though|while))\b|无论|不管|不论|即使|哪怕")
# A clause that sets something aside. "Without" does not make a rule universal, so it is kept apart.
_DISMISS = re.compile(_REGARDLESS.pattern + r"|(?i:\bwithout\b)|无需|不必|不用")
_PROHIBIT = re.compile(
    r"(?i)\b(?:do not|don't|never|must not|mustn't|should not|shouldn't|shall not|cannot|can't|may not|"
    r"not to|avoid|no need to|refrain from)\b|不要|不得|禁止|不应|切勿|不能|不可|避免|请勿")
_OPENS = re.compile(
    r"(?i)\b(?:only (?:after|if|once|when|where|while)|if|when(?:ever)?|once|after|unless|provided(?: that)?|"
    r"until|before|where|while|during|as long as|in case(?: of)?|every time|each time|any time)\b")
_ZH_PART = re.compile(r"[^，,；;。：:]+")
_ZH_OPEN = re.compile(r"^\s*(?:并且|而且|并|且)?(?:如果|若是|假如|每当|凡是|一旦|只有|仅在|除非|只要|当|若)")
_ZH_CLOSE = re.compile(r"(?:的时候|的情况下|情况下|的话|之后|以后|之前|时|后)\s*$")
_CLAUSE_END = re.compile(r"[,;:，；：]|\bthen\b")
_INSTRUCTION = re.compile(r"(?i)^(?:(?:please\s+)?(?:always|never)\b|请?务必)")
# A reviewer's instruction line. It is not one of the index fields, so the note reader leaves its label in the text.
_INSTRUCTION_LINE = re.compile(r"(?i)^(?:instructions?|rule|policy|guidance|操作指引|操作说明|指引|规则)\s*[:：]\s*(?=\S)")
# An action that finds out which case this is. Unlike a fix, it is safe to do every time.
_DIAGNOSTIC = re.compile(
    r"(?i)\b(?:check|compare|confirm|verify|inspect|examine|review|look (?:at|for|up|into)|find out|"
    r"see (?:if|whether)|identify|determine|trace|ask)\b|检查|核对|核实|确认|查看|比较|对比|排查")
_CJK = re.compile(r"[\u3400-\u9fff]")
# Words that describe any case. They cannot tell one recorded cause from another.
_PLAIN = {stem(w) for w in sim._GENERIC} | {stem(w) for w in (
    'happen occur appear recur arise persist again see seen show shown notice observe return time first '
    'confirm verify compare ensure sure make whether already just instruction rule policy guidance').split()} | set(
    '服务 系统 问题 数据 检查 确认 是否 需要 进行 情况 出现 发生 时候 之后 以后 然后 如果 一律 必须 应该 可以 处理'.split())


def _rule_parts(sentence, symptom=frozenset()):
    """Split a rule into when it applies, what it tells the reader to do, and what it sets aside.

    A clause opened by "even if", "regardless of" or "without" is not a condition. It names something
    the rule ignores. "When orders are stuck restart the service" has no comma to end the clause. With
    the symptom wording given, a clause that opens the sentence by restating the symptom ends where that stops.
    """
    spans, ignored = [], []
    for match in _DISMISS.finditer(sentence):
        stop = _CLAUSE_END.search(sentence, match.end())
        ignored.append((match.start(), match.end(), stop.start() if stop else len(sentence)))

    def set_aside(position):
        return any(begin <= position < stop for begin, _, stop in ignored)

    for match in _OPENS.finditer(sentence):
        if set_aside(match.start()):
            continue
        stop = _CLAUSE_END.search(sentence, match.end())
        finish = stop.start() if stop else len(sentence)
        later = [begin for begin, _, _ in ignored if match.end() <= begin < finish]
        if later:
            finish = min(later)
        if symptom and not stop and not later and not words(sentence[:match.start()]):
            seen, pieces = 0, list(re.finditer(r'\S+', sentence[match.end():]))
            for number, piece in enumerate(pieces):
                found = words(piece.group())
                if found - symptom - _PLAIN:
                    if seen >= 2 and number:
                        finish = match.end() + piece.start()
                    break
                seen += len(found & symptom)
        spans.append((match.start(), match.end(), finish, finish))
    for part in _ZH_PART.finditer(sentence):
        # A Chinese clause is marked at its start, at its end, or both. Keep its words, not the markers.
        opened, closed = _ZH_OPEN.search(part.group()), _ZH_CLOSE.search(part.group())
        if _CJK.search(part.group()) and (opened or closed) and not set_aside(part.start()):
            spans.append((part.start(), part.start() + (opened.end() if opened else 0),
                          part.start() + (closed.start() if closed else len(part.group())), part.end()))
    conditions = ' '.join(sentence[body:finish] for _, body, finish, _ in spans)
    dismissed = ' '.join(sentence[body:stop] for _, body, stop in ignored)
    action, at = [], 0
    for begin, stop in sorted([(span[0], span[3]) for span in spans] + [(begin, stop) for begin, _, stop in ignored]):
        action.append(sentence[at:max(at, begin)])
        at = max(at, stop)
    action.append(sentence[at:])
    return conditions, ' '.join(action), dismissed


def _mentions(shared):
    """One shared word, or two shared two-character pieces of Chinese text."""
    pieces = sum(1 for t in shared if _CJK.match(t))
    return len(shared) - pieces + pieces // 2


def _is_rule(claim):
    """A sentence that tells the next analyst what to do."""
    if claim['label'] in SYMPTOM | CAUSE | VERIFY | LIMIT | {'contact'}:
        return False
    text = claim['text']
    return bool(claim['label'] in FIX | {'instruction'} or _ACTION.search(text) or _pricing_action(claim)
                or _INSTRUCTION.search(text))


def general_rules(note):
    """Rules that claim to cover a symptom, not one diagnosed case.

    A note that records its own cause is a case report, so its fix is read as applying
    to that cause. A word such as "always" or "whenever" removes that reading.
    """
    own_cause = any(c['label'] in CAUSE for c in note['claims'])
    rules = []
    for claim in note['claims']:
        prefix = _INSTRUCTION_LINE.match(claim['text']) if not claim['label'] else None
        if prefix:
            # Judge the instruction by its own words. The label would count as wording of the rule.
            claim = dict(claim, label='instruction', text=claim['text'][prefix.end():])
        if _is_rule(claim) and (not own_cause or _UNIVERSAL.search(claim['text']) or _REGARDLESS.search(claim['text'])):
            rules.append(claim)
    return rules


def _distinct(text, common):
    """Wording that could identify a cause: not the symptom, not filler, not a single character."""
    return {t for t in words(text) - common - _PLAIN if not (len(t) == 1 and _CJK.match(t))}


def _cases(cards):
    """Group records by source: what was seen, the recorded causes and the recorded checks."""
    groups = defaultdict(list)
    for card in cards:
        if card['kind'] == 'note':
            groups[card['source']].append(card)
    for group in groups.values():
        causes = [c for c in group if _label(c) in CAUSE]
        if causes:
            seen = words(' '.join([_subject(group[0])] + [c['summary'] for c in group if _label(c) in SYMPTOM]))
            yield seen, causes, [c for c in group if _label(c) in VERIFY]


def _recorded_causes(rule, stated, cases):
    """Recorded cases with the symptom this rule is about, one entry per distinct cause."""
    text = rule['text']
    told = words(_rule_parts(text)[0]) - _PLAIN
    matched, common = [], set(stated)
    for symptom, causes, checks in cases:
        jaccard, contained, shared = overlap(stated, symptom)
        if jaccard >= 0.35 or (contained >= 0.6 and len(shared) >= 3) or (len(told) >= 2 and told <= symptom):
            matched.append((causes, checks))
            common |= symptom
    mine, script, recorded = _distinct(text, common), bool(_CJK.search(text)), []
    for causes, checks in matched:
        wording = ' '.join(c['summary'] for c in causes)
        support = ' '.join(c['summary'] for c in checks)
        if script != bool(_CJK.search(wording)) and not mine & words(wording + ' ' + support):
            continue  # Another language with no shared term. It cannot be compared by wording.
        if any(tier(words(wording), words(' '.join(c['summary'] for c in other)))[0] in ('same', 'close')
               for other, _ in recorded):
            continue  # The same cause recorded on another case.
        recorded.append((causes, checks))
    return common, mine, recorded


def _coverage(rule, common, mine, recorded):
    """Sort the recorded causes by what the rule does with each one.

    named: the condition mentions it, or the action is a check for it. fits: the action is a fix
    worded like it. ignored: the rule sets it aside. unnamed: the rule does not mention it.
    """
    conditions, action, aside = _rule_parts(rule['text'], common)
    condition, doing, dropped = (_distinct(part, common) for part in (conditions, action, aside))
    checking = bool(_DIAGNOSTIC.search(action))
    found = dict(named=[], fits=[], ignored=[], unnamed=[], when=words(conditions), condition=condition)
    for causes, checks in recorded:
        marks = _distinct(' '.join(c['summary'] for c in causes), common)
        support = _distinct(' '.join(c['summary'] for c in checks), common)
        best = max(causes, key=lambda c: (len(mine & words(c['summary'])), c['id']))
        # The action may be the recorded check itself: most of that check's wording, not one shared word.
        is_check = _mentions(doing & support) >= 2 and len(doing & support) >= 0.75 * len(support)
        if _mentions(dropped & marks) or _mentions(dropped & (marks | support)) >= 2:
            kind = 'ignored'
        elif (_mentions(condition & marks) or _mentions(condition & (marks | support)) >= 2 or is_check
              or (checking and _mentions(doing & marks))):
            kind = 'named'
        else:
            # A fix worded like one cause is right for that cause. It says nothing about the others.
            kind = 'fits' if _mentions(doing & marks) else 'unnamed'
        found[kind].append((best, checks[0]['summary'] if checks else ''))
    return found


def _blanket_rules(note, cards, settled=()):
    """Hold a rule that gives one action for a symptom whose recorded cases have other causes.

    Returns (counterexamples, causes the rule covers, causes it leaves out without being held).
    A rule is held in three situations. It says it always applies, or its only condition restates
    the symptom, and a recorded cause is not mentioned. It sets a recorded cause aside ("even if",
    "without waiting for"). Or the note gives no cause of its own, the rule has no condition, and
    two or more recorded causes are not mentioned.
    A rule whose condition names a recorded cause, whose action is a check for one, or that depends
    on some other condition, is not held. Sentences on one line are read together.
    Wording is compared, not meaning, and only within one language.
    """
    rules = general_rules(note)
    if not rules:
        return [], [], []
    own_cause = any(c['label'] in CAUSE for c in note['claims'])
    stated = words(' '.join([note['title']] + [c['text'] for c in note['claims'] if c['label'] in SYMPTOM]))
    cases = list(_cases(cards))
    judged, together = [], defaultdict(set)
    for rule in rules:
        if _PROHIBIT.search(_rule_parts(rule['text'])[1]):
            continue  # A prohibition is the cautious direction. It is left to the reviewer.
        common, mine, recorded = _recorded_causes(rule, stated, cases)
        if recorded:
            found = _coverage(rule, common, mine, recorded)
            for kind in ('unnamed', 'fits'):
                # Named by the known patterns earlier in the review.
                moved = [e for e in found[kind] if (rule['line'], e[0]['source']) in settled]
                found[kind] = [e for e in found[kind] if e not in moved]
                found['named'].extend(moved)
            together[rule['line']].update(cause['source'] for cause, _ in found['named'])
            judged.append((rule, common, found))
    failed, satisfied, left_out = [], [], []

    def item(rule, cause, why, check=''):
        return dict(line=rule['line'], claim=rule['text'], check='recorded cause', existing=ref(cause),
                    existing_text=cause['summary'], why=why + (f' Recorded check: "{check}"' if check else ''))

    for rule, common, found in judged:
        text = rule['text']
        # "First sign out. If that fails, check the role." is one instruction. A cause that one
        # sentence of the line names is not held against the sentence beside it.
        covered = together[rule['line']]
        unnamed = [e for e in found['unnamed'] if e[0]['source'] not in covered]
        named, fits, when, condition = found['named'], found['fits'], found['when'], found['condition']
        satisfied.extend(item(rule, cause, 'The rule mentions this recorded cause or its check.') for cause, _ in named)
        satisfied.extend(item(rule, cause, 'The action is worded like this recorded cause.') for cause, _ in fits)
        failed.extend(item(rule, cause, f'The rule sets aside a cause that a recorded case had: "{cause["summary"]}" '
                           'Remove that clause, or say what makes the action safe in that case.', check)
                      for cause, check in found['ignored'][:3])
        # "When orders are stuck" restates the symptom. It does not say which case the rule is for.
        # One word of its own is allowed, because the same symptom is rarely worded the same way twice.
        told = when - _PLAIN
        restates = bool(when) and (not condition or (len(told & common) >= 2 and 3 * len(told - common) <= len(told)))
        declared = bool(_UNIVERSAL.search(text) or _REGARDLESS.search(text) or restates)
        depends = bool(condition) and not restates  # on something other than the symptom
        blanket = bool(unnamed) and not named and not covered and (
            _REGARDLESS.search(text) or (not depends and (
                declared or (not own_cause and not when and not fits and len(unnamed) >= 2))))
        if not blanket:
            left_out.extend(dict(line=rule['line'], claim=text, existing_cause=cause['summary'], existing=ref(cause),
                                 existing_check=check) for cause, check in unnamed[:3])
            continue
        for cause, check in unnamed[:3]:
            failed.append(item(
                rule, cause,
                f'A recorded case with this symptom had a cause that this rule does not mention: "{cause["summary"]}" '
                'Say when the rule applies, or add the check that tells the cases apart.'
                if len(unnamed) == 1 else
                f'This symptom has {len(unnamed) + len(fits)} recorded causes and the rule gives one action for all of them. '
                f'One is: "{cause["summary"]}" Say which cause the rule applies to, or add the check that tells them apart.',
                check))
    return failed, satisfied, left_out


def _missing(note, related, cards, competing):
    text = note['text']
    labels = {c['label'] for c in note['claims']}
    claims = ' '.join(c['text'] for c in note['claims'])
    has_cause = bool(labels & CAUSE) or any(rx.search(claims) for key, rx in kb.CUES if key == 'finding')
    has_fix = bool(labels & FIX) or bool(_ACTION.search(claims)) or any(_pricing_action(c) for c in note['claims'])
    gaps = []

    def gap(what, why, see=None):
        gaps.append(dict(what=what, why=why, see=see))

    top = related[0][2] if related else 0
    sources = {card['source'] for card, _, score in related if score >= top * 0.5}
    near = [card for card in cards if card['source'] in sources]
    verified = any(c['label'] in VERIFY and not re.search(
        r'(?i)\b(?:TBD|pending|unknown|unspecified|unverified)\b|待确认|待验证|尚未验证', c['text'])
                   for c in note['claims'])
    if (has_cause or has_fix) and not verified:
        checks = [c for c in near if c['kind'] == 'note' and _label(c) in VERIFY]
        gap('verification', 'The note states a cause or a fix and no way to confirm it.'
            + (f' Existing check on this topic: "{checks[0]["summary"]}"' if checks else ''),
            ref(checks[0]) if checks else None)
    for item in ([] if verified else competing):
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
    try:
        date.fromisoformat(note['date'])
    except ValueError:
        gap('date', 'Provide one valid observation date in YYYY-MM-DD format. Rules and owners change over time.')
    for claim in note['claims']:
        if (claim['label'] not in SYMPTOM | CAUSE | VERIFY | {'contact'}
                and (_ACTION.search(claim['text']) or _pricing_action(claim)
                     or (claim['label'] in FIX and not negated(claim['text'])))
                and not (_CONDITION.search(claim['text']) or _GUARDED.search(claim['text']))):
            gap('precondition', f'Line {claim["line"]} gives an action with no condition for when it applies.')
            break
    limits = [c for c in near if c['kind'] == 'note' and _label(c) in LIMIT - {'scope', '范围'}
              and _squash(c['summary']) not in _squash(claims)]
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


def _retire(page, withdrawals, gaps):
    """Only remove an exact owner claim, never an incidental mention or guessed line."""
    remove = set()
    for previous in withdrawals:
        target = _squash(previous['existing_text'])
        for n, line in enumerate(page.splitlines()):
            if previous['name'].casefold() not in line.casefold():
                continue
            cleaned = _LIST_ITEM.sub('', line.strip())
            cleaned = re.sub(r'\s+\[[^\[\]]*\d{4}-\d{2}-\d{2}\]$', '', cleaned)
            if _squash(cleaned) == target and not kb.SKIP.search(line):
                remove.add(n)
            elif not re.search(r'(?i)\b(?:no longer|formerly|previously)\b|不再|曾经', cleaned):
                gaps.append(dict(what='owner wording', why=(
                    f'Check page line {n + 1}. Its text differs from the previous assignment. '
                    'Review its scope and mark any obsolete wording as historical.'),
                    see=previous['existing']))
    return remove


def _patch(page, name, place, items, retire=()):
    """Unified diff for review. The page itself is never written.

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
                depth = len(text.lstrip()) - len(text.lstrip().lstrip('#'))
                if len(shared) >= 2 or jaccard >= 0.5:
                    # A document title can overlap more than a specific subsection.
                    # Prefer a relevant subsection, never the end of another section.
                    heads.append((depth > 1, len(shared), jaccard, -n))
        if heads:
            _, _, _, position = max(heads)
            start = -position
            depth = len(old[start].lstrip()) - len(old[start].lstrip().lstrip('#'))
            stop = len(old)
            for n in range(start + 1, len(old)):
                line = old[n].lstrip()
                if line.startswith('#'):
                    stop = n
                    break
            while stop - 1 > start and not old[stop - 1].strip():
                stop -= 1
            if depth > 1 or stop == len(old):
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
        if n not in retire:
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
                retire_lines=sorted(n + 1 for n in retire),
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
    scope = _scope(' '.join([note['title']] + [c['text'] for c in note['claims']
                                                if c['label'] in {'scope', '范围'}]))
    # A single market or system in the body can scope an otherwise generic title.
    body = _scope(' '.join(c['text'] for c in note['claims']))
    for dimension, vals in body.items():
        if not scope[dimension] and len(vals) == 1:
            scope[dimension] = vals
    sources = _source_scopes(cards)
    existing = [(card, label, piece, words(piece), _context(piece, sources[card['source']]))
                for card, label, piece in _statements(cards)]
    comparable = [c for c in cards if c['kind'] != 'query'
                  and not _apart(scope, _context(c['summary'], sources[c['source']]))]
    related = _rank(comparable, note_terms, max(limit, 8))
    repeats, conflicts, fresh, on_record = [], [], [], []
    different_scope = []
    counterexamples, safeguards = _counterexamples(note, cards, scope, sources)
    # The patterns above explain one known risk in detail. The next check needs none:
    # its counterexamples are the cases on record, so it covers other wording and other domains.
    cited = {(c['line'], c['existing']['source']) for c in counterexamples + safeguards}
    general, named, left_out = _blanket_rules(note, comparable, {(c['line'], c['existing']['source']) for c in safeguards})
    counterexamples.extend(c for c in general if (c['line'], c['existing']['source']) not in cited)
    safeguards.extend(c for c in named if (c['line'], c['existing']['source']) not in cited)
    owner_repeats, owner_conflicts, withdrawals, beside = _owners(note, cards)
    settled = {r['line'] for r in owner_repeats} | {c['line'] for c in owner_conflicts}
    for claim in note['claims']:
        if claim['label'] == 'contact':
            if claim['line'] not in settled:
                fresh.append(claim)
            continue
        key = _squash(claim['text'])
        exact = None
        context = _context(claim['text'], scope)
        mine = words(claim['text'])
        clashes, twin, nearest = [], None, None
        for card, label, piece, theirs, other_context in existing:
            if label == 'contact':
                continue
            level, score = tier(mine, theirs)
            if not level and key != _squash(piece):
                continue
            apart = _apart(context, other_context)
            if apart:
                if level in ('same', 'close') and len(different_scope) < 20:
                    different_scope.append(dict(line=claim['line'], claim=claim['text'], dimensions=apart,
                                                existing=ref(card), existing_text=piece))
                continue
            if key == _squash(piece):
                exact = exact or card
                continue
            reasons = disagreement(claim['text'], piece, claim['label'], label) if level != 'related' else []
            if reasons:
                clashes.append((score, card['id'], card, piece, reasons))
            elif (level == 'same' and (twin is None or score > twin[0])
                  and not (_pricing_action(claim) or claim['label'] in FIX or label in FIX)
                  and bool(_CONDITION.search(claim['text'])) == bool(_CONDITION.search(piece))):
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
    for item in _other_causes(note, comparable, {(r['line'], r['claim']) for r in repeats}):
        if not item.pop('same_ticket'):
            competing.append(item)
        elif not any(c['line'] == item['line'] for c in conflicts):
            conflicts.append(dict(line=item['line'], claim=item['claim'], type='different cause on the same ticket',
                                  detail='this ticket already records another cause',
                                  existing_text=item['existing_cause'], existing=item['existing']))
    held = {c['line'] for c in conflicts + counterexamples}
    gaps = _missing(note, related, comparable, competing)
    listed = {c['existing']['source'] for c in counterexamples + competing}
    left_out = [c for c in left_out if c['existing']['source'] not in listed]
    if note['withheld']:
        gaps.append(dict(what='withheld text', why='Remove sensitive text or shorten long claims before review.', see=None))
    if page is not None:
        retire = _retire(page, withdrawals, gaps)
    systems = kb.uniq(s.upper() for s in kb.SYS.findall(note['title'] + ' ' + text))
    place = _place(note, related, systems[0] if len(systems) == 1 else '')
    known = {t for card in cards for t in card['tables']}
    cite = ', '.join(filter(None, [', '.join(note['tickets'][:3]), note['date']]))
    items = list(dict.fromkeys((c['write'] + (f' [{cite}]' if cite else ''), beside.get(c['line']))
                               for c in fresh if c['line'] not in held))
    insert = [text for text, _ in items]
    if conflicts or counterexamples or (on_record and insert):
        verdict = 'hold'
    elif note['withheld']:
        verdict = 'revise'
    elif not insert:
        verdict = 'duplicate'
    elif gaps:
        verdict = 'revise'
    else:
        verdict = 'add' if place['new_section'] else 'merge'
    if verdict not in ('add', 'merge'):
        insert = []
    edit = dict(action={'hold': 'resolve the conflicting evidence first', 'duplicate': 'no edit needed',
                        'revise': 'supply the missing conditions and resubmit',
                        'add': 'propose a new section', 'merge': 'propose an edit to the existing section'}[verdict],
                section=place['section'], after=place['anchor'], insert=insert,
                drop_lines=sorted({r['line'] for r in repeats}), hold_lines=sorted(held))
    if page is not None and insert:
        edit['patch'] = _patch(page, page_name or 'page.md', place, items, retire)
    place.pop('anchor_text', None)
    return dict(
        verdict=verdict,
        counterexamples=counterexamples, safeguards=safeguards, scope_differences=different_scope,
        counts=dict(duplicates=len(repeats), contradictions=len(conflicts), other_causes=len(competing) + len(left_out),
                    missing=len(gaps), new=len(fresh), on_record_conflicts=len(on_record)),
        placement=place, duplicates=repeats, contradictions=conflicts, on_record_conflicts=on_record,
        other_causes=[{k: v for k, v in item.items() if k != 'check'} for item in competing] + left_out,
        withdrawals=withdrawals, missing=gaps,
        new=[dict(line=c['line'], claim=c['text'], nearest=c.get('nearest')) for c in fresh],
        tables=dict(known=[t for t in note['tables'] if t in known],
                    new=[t for t in note['tables'] if t not in known]),
        related=[dict(ref(card), shared=shared, score=score) for card, shared, score in related[:limit]],
        edit=edit, withheld_lines=note['withheld'],
        note='Review cues only. No automatic approval. A human must check the sources and approve the exact edit.')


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
