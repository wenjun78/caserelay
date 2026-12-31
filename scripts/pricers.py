"""Build a read-only pricing contact directory from named, line-level Jira evidence."""
from collections import defaultdict
from datetime import date
import re
import unicodedata

import contacts
import knowledge as kb

# Scope aliases are exact. A region never implies any of its component markets.
_MARKETS = {
    'MY': 'Malaysia 马来西亚 大马', 'IN': 'India 印度', 'SG': 'Singapore 新加坡',
    'CN': 'China 中国', 'JP': 'Japan 日本', 'AU': 'Australia 澳大利亚 澳洲',
    'NZ': '新西兰', 'GB': 'UK 英国', 'US': 'USA 美国', 'DE': 'Germany 德国',
    'FR': 'France 法国', 'KR': 'Korea 韩国', 'TW': '台湾', 'HK': '香港',
    'TH': 'Thailand 泰国', 'VN': 'Vietnam 越南', 'PH': 'Philippines 菲律宾',
    'ID': 'Indonesia 印尼', 'APAC': '亚太', 'SEA': '东南亚', 'GLOBAL': '全球',
    'NA': '北美', 'EMEA': '', 'APJ': '', 'LATAM': '', 'ASEAN': '', 'ANZ': '',
    'GCR': '大中华', 'BR': 'Brazil 巴西', 'CA': 'Canada 加拿大',
}
_MARKET = {s.casefold(): code for code, names in _MARKETS.items() for s in [code, *names.split()]}
_TERM = re.compile(r'(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9-]*(?![A-Za-z0-9])|'
                   + '|'.join(s + '区?' for s in _MARKET if not s.isascii()))
_KEY = re.compile(r'[A-Z][A-Z0-9_]{0,31}-[1-9][0-9]*')
_PRICE = re.compile(r'(?i)(?<![a-z])pricers?(?![a-z])|定价人|定价员|(?:价格|定价|报价)(?:负责人|联系人|对接人)')
_CONTACT = re.compile(r'(?i)\b(?:who|contacts?|owners?|responsible|focals?|pic|poc|team|leads?)\b|谁|找哪|负责|联系人|对接人')
_PRICING = re.compile(r'(?i)\b(?:pricing|prices?)\b|价格|定价|报价')


def _market(word):
    # Distinguish the country code IN from a preposition and MY from a pronoun.
    return '' if word in ('in', 'In', 'my', 'My', 'us', 'Us') else _MARKET.get(word.casefold().rstrip('区'), '')


def _parse(text):
    """Reuse the contact grammar, allowing one explicit custom uppercase system."""
    line = re.sub(r'^[-*•]\s+', '', text.rstrip('.。!！'))
    line = re.sub(r'定价[人员](?=\s*[:：])', '定价负责人', line)
    if re.search(r'(?i)\b(?:no(?! longer)|not|maybe|perhaps|possibly|might|uncertain|unconfirmed)\b', line):
        return None
    for basis, rule in contacts._RULES:
        match = rule.fullmatch(line)
        if not match:
            continue
        name = contacts._identity(match['p'])
        if not name or name.casefold() in {'na', 'nil', 'null', 'unsure', 'unnamed', 'nobody', 'anonymous'}:
            continue
        topic = re.sub(r'(?i)\bteam\b|团队', ' ', match['t'])
        markets = {_market(w) for w in _TERM.findall(topic)} - {''}
        if len(markets) > 1:
            continue
        topic = _TERM.sub(lambda m: ' ' if _market(m[0]) else m[0], topic)
        system = ''
        if not kb.SYS.search(topic):
            codes = [word for word in _TERM.findall(topic)
                     if re.fullmatch('[A-Z][A-Z0-9]{1,11}', word) and
                     word not in {'PRICER', 'PRICING', 'PRICE', 'COST', 'OWNER', 'POC', 'PIC',
                                  'TEAM', 'FOR', 'THE', 'SYSTEM', 'TBD', 'TBC', 'UNKNOWN'}]
            if len(codes) == 1:
                system = codes[0]
                topic = _TERM.sub(lambda m: ' ' if m[0] == system else m[0], topic)
        parsed = contacts._topic(topic.strip())
        if parsed and parsed[0] == 'price':
            return name, system or parsed[1], next(iter(markets), ''), basis


def _status(reports):
    active = [s['date'] for basis, s in reports if basis == 'explicit']
    withdrawn = [s['date'] for basis, s in reports if basis == 'former']
    if withdrawn and (not active or '' in withdrawn or '' in active or max(withdrawn) >= max(active)):
        return 'former'
    if not active:
        return 'referral'
    return 'reported' if max(active) else 'verify'


def directory(view):
    """Count distinct tickets, never derive owners from handlers or message authors."""
    groups = defaultdict(dict)
    for c in view:
        if (c.get('part') != 'Jira issue' or not _KEY.fullmatch(c.get('source', ''))
                or not isinstance(c.get('line'), int) or c['line'] <= 0):
            continue
        if c.get('kind') == 'contact':
            if c.get('role') != 'price':
                continue
        elif c.get('kind') != 'note' or c.get('basis') not in ('candidate', 'reported'):
            continue
        text = c['summary'].strip()
        if (not 1 <= len(text) <= 240 or '@' in text or kb.SKIP.search(text) or '[address omitted]' in text
                or not (_PRICING.search(text) or _PRICE.search(text))):
            continue
        item = _parse(text)
        if not item:
            continue
        name, system, market, basis = item
        if c['kind'] == 'contact' and (name != c['name'] or basis != c['basis']):
            continue
        try:
            day = date.fromisoformat(c.get('date', '')).isoformat()
        except (ValueError, TypeError):
            day = ''
        src = dict(key=c['source'], line=c['line'], date=day, text=text)
        # The same line can produce a contact and a candidate. The latter carries
        # the originating comment's date, including a deliberately unknown date.
        group = groups[name, system, market]
        at = src['key'], src['line']
        if at not in group or c.get('basis') == 'candidate':
            group[at] = (basis, src)

    rows = []
    names = defaultdict(set)
    former = defaultdict(set)
    for (name, system, market), lines in groups.items():
        reports = list(lines.values())
        status = _status(reports)
        sources = sorted((s for _, s in reports), key=lambda s: (s['date'], s['key'], s['line']), reverse=True)
        if status in ('reported', 'verify'):
            names[system, market].add(name)
        if status == 'former':
            former[name].add((system, market))
        rows.append(dict(name=name, system=system, market=market, status=status,
                         last_date=sources[0]['date'], count=len({s['key'] for s in sources}), sources=sources))
    for row in rows:
        name, system, market = row['name'], row['system'], row['market']
        if row['status'] == 'reported' and (
                not system or not market or len(names[system, market]) > 1
                or any(s in ('', system) and m in ('', market) for s, m in former[name])):
            row['status'] = 'verify'
    order = ('reported', 'verify', 'referral', 'former')
    return sorted(rows, key=lambda r: (order.index(r['status']), r['market'], r['system'], r['name']))


_FILLER = set(('a all an and any are as by can contacts contact countries country could current currently directory do does '
               'find focal focals for from get give handle handles have i in is jira kb know knowledge base lead '
               'leads list listing market markets me my name names of on only or our owner owners person people '
               'pic please poc point price prices pricer pricers pricing provide region regions responsible '
               'role show source sources system systems team the their ticket tickets this case issue to u us what which who '
               'whom with would you').split())
_ZH = re.compile(r'所有|全部|名单|名录|列表|目录|负责[人]?|定价[人员]?|价格|报价|联系人|对接人|有哪些|'
                 r'查询|请问|给我|显示|查看|列[出举]|团队|市场|地区|区域|系统|当前|工单|证据|来源|'
                 r'谁|有|是|的|和|在|为|及|请|找|帮|我|哪|个|位|人|们|吗|呢|叫|什么|名字|附上|这|该|张|单')
_LIST = re.compile(r'(?i)\b(?:all|any|list|listing|directory|pricers|owners|contacts|names|people)\b|所有|全部|名单|名录|列表|目录|列[出举]|有哪些|哪些|都有谁')


def _scope(ticket, systems):
    # Avoid guessing from the handler, commenters, previous tickets or quoted history.
    lines = [ticket.get('title', '')]
    lines.extend(e['text'] for e in ticket.get('evidence', []) if e.get('field') in ('Scope', '范围'))
    words = _TERM.findall(' '.join(lines))
    codes = {w.upper() for w in words if w.upper() in systems or kb.SYS.fullmatch(w)}
    markets = {_market(w) for w in words} - {''}
    return codes, markets


def answer(rows, question, lang='en', ticket=None):
    """Recognize directory requests. Never broaden an unrecognized filter to all people."""
    q = unicodedata.normalize('NFKC', question)
    q = re.sub(r"(?i)\bwho['’]s\b", 'who is', q)
    if not (_PRICE.search(q) or (_PRICING.search(q) and _CONTACT.search(q))):
        return None
    zh = str(lang).lower().startswith('zh')
    systems = {r['system'] for r in rows if r['system']}
    selected, markets = set(), set()
    unknown = False
    # Keep lower-case 'my' from returning every market for ambiguous requests.
    if re.search(r'\b[Mm]y\b', q):
        q = re.sub(r'\b[Mm]y\b', 'MY', q) if kb.SYS.search(q) else q
        unknown = bool(re.search(r'\b[Mm]y\b', q))
    for word in _TERM.findall(q):
        if _market(word):
            markets.add(_market(word))
        elif word.upper() in systems or kb.SYS.fullmatch(word):
            selected.add(word.upper())
        elif word.casefold() not in _FILLER:
            unknown = True
    if re.search(r'[\u3400-\u9fff]|\d', _ZH.sub('', _TERM.sub(' ', q))):
        unknown = True
    if not unknown and not _LIST.search(q) and not markets and not selected:
        selected, markets = _scope(ticket or {}, systems)
        if len(selected) != 1 or len(markets) != 1:
            return ('请说明系统和市场，或打开定价人名录查看所有记录。' if zh else
                    'Which system and market? Open the pricer directory to see all records.')
    matches = [r for r in rows if not unknown and (not markets or r['market'] in markets)
               and (not selected or r['system'] in selected)]
    if not matches:
        return ('未找到符合范围的定价联系人记录。请核对系统和市场，或查看定价人名录。' if zh else
                'No matching pricer evidence. Check the system and market or open the pricer directory.')
    labels = (dict(reported='工单记录', verify='需核实', referral='仅转介', former='已不再负责') if zh else
              dict(reported='reported', verify='verify scope or conflicting reports',
                   referral='referral only', former='former'))
    out = [('定价联系人来自工单记录，请核实当前职责。日期为工单更新日或评论日期。' if zh else
            'Reported pricing contacts. Confirm current responsibility. Dates refer to issue updates or comments.')]
    for r in matches:
        # A later referral cannot substantiate an earlier assignment or withdrawal.
        basis = {'former': 'former', 'referral': 'referral'}.get(r['status'], 'explicit')
        s = next((s for s in r['sources'] if (_parse(s['text']) or ('',))[-1] == basis), r['sources'][0])
        out.append(f"{r['name']} · {r['market'] or '—'} / {r['system'] or '—'} · {labels[r['status']]} · "
                   f"{s['key']} L{s['line']} · {s['date'] or '—'}")
    return '\n'.join(out)
