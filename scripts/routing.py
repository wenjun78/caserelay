"""Offline suggestions from the visible Jira snapshot. There are no Jira writes here."""
from collections import defaultdict
import re
from statistics import median
import unicodedata

import similarity as sim


def enrich(packet, row):
    """Keep private grouping fields out of all public-facing cards."""
    if 'routing' not in row:
        return packet
    info = row['routing']
    packet['_routing'] = info
    focus = packet['focus']
    if row['status'] == 'resolved':
        if info.get('name') and not info.get('exclude'):
            focus['handler'] = info['name']
        for field in ('elapsed_hours', 'work_hours'):
            if field in info:
                focus[field] = round(info[field], 3)
    return packet


# Cautious duplicate detection. Matching a headline alone is insufficient.
_IDS = re.compile(r'(?i)(?<![a-z\d])(?:[a-z\d]+(?:[-_.][a-z\d]+)*)(?![a-z\d])')
_OUTCOME = re.compile(r'(?i)(?:jira resolution field|prior resolution field|reported in a jira comment|'
                      r'\b(?:root cause|resolution|verification|workaround|next check|diagnosis)\s*[:：]|'
                      r'(?:验证|根因|修复|处理方法)\s*[:：])')


def _norm(text):
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', text).casefold()))


class _Entry:
    """A ticket's short problem statement, not its outcome or a candidate's name."""
    def __init__(self, packet):
        self.packet = packet
        record = packet['record']
        self.key = record['source']
        self.project = self.key.partition('-')[0]
        self.status = record['status']
        self.title = record['title'].removeprefix(self.key + ' · ')
        self.info = packet.get('_routing', {})
        self.created = sim._stamp(record.get('when'))[0]
        self.done = sim._stamp(self.info.get('ended') or record.get('updated'))[0]
        preview = _OUTCOME.split(packet['focus']['summary'], maxsplit=1)[0].strip()
        if preview == 'Consult the original issue for the full details.':
            preview = ''
        body = self.title + ' ' + preview
        words, markets = sim._features(body)
        self.scope = (markets, words & sim._SYSTEM, words & sim._ENV)
        self.words = words - sim._SYSTEM - sim._ENV
        self.topics = words & sim._TOPIC
        self.symptoms = words & sim._SYMPTOM
        self.mechanisms = words & sim._MECHANISM
        self.ids = {v.upper() for v in _IDS.findall(body)
                    if len(v) >= 4 and any(c.isdigit() for c in v) and v.upper() not in markets
                    and v.upper() != self.key}
        self.headline = _norm(self.title)
        self.details = _norm(preview)


def _in_scope(a, b):
    for left, right in zip(a.scope, b.scope):
        if left and right and left.isdisjoint(right):
            return False
    # Matching country does not override conflicting sales organizations.
    x, y = ({m for m in obj.scope[0] if m[-1].isdigit()} for obj in (a, b))
    return not (x and y and x.isdisjoint(y))


def _duplicate(a, b, common):
    if a.ids != b.ids or a.scope != b.scope:
        return ''
    if a.symptoms != b.symptoms or a.mechanisms != b.mechanisms:
        return ''
    # A known topic with a known symptom, or the same headline in any subject. Either way
    # the identifier or the full detail still has to match below.
    if not ((a.topics & b.topics and (a.symptoms or a.mechanisms)) or (a.headline and a.headline == b.headline)):
        return ''
    if a.ids and (a.headline == b.headline or len(common) >= 0.8 * len(a.words | b.words)):
        return 'Same affected identifier and matching issue details. Confirm the incident and date.'
    if (a.details and len(a.details) >= 15 and a.details == b.details and a.headline == b.headline
            and len(common) >= 3):
        return 'Same title and symptom details. Confirm the affected item and date.'
    return ''


def _recommend(matches):
    groups = defaultdict(list)
    names = defaultdict(set)
    for match in matches:
        identity, name = match.info.get('identity'), match.info.get('name')
        if identity and name and not match.info.get('exclude'):
            groups[identity].append(match)
            names[name.casefold()].add(identity)
    candidates = []
    for entries in groups.values():
        entries.sort(key=lambda x: (x.done, x.key), reverse=True)
        name = entries[0].info['name']
        if len(names[name.casefold()]) > 1:
            continue  # Display names alone cannot distinguish these accounts.
        # These are issue-level figures. Do not blend duration and work estimates.
        metric, hours = 'unknown', []
        for unit, field in [('worklog', 'work_hours'), ('elapsed', 'elapsed_hours')]:
            measured = [m.info[field] for m in entries if m.info.get(field) is not None]
            if measured:
                metric, hours = unit, measured
                break
        candidates.append(dict(name=name, count=len(entries), metric=metric, timed=len(hours),
                               median_hours=round(median(hours), 3) if hours else None,
                               keys=[e.key for e in entries[:5]]))
    # Higher relevant count first. Prefer measured work over elapsed fallback on count ties.
    # Compare medians only within the same metric.
    priority = {'worklog': 0, 'elapsed': 1, 'unknown': 2}
    candidates.sort(key=lambda h: (-h['count'], priority[h['metric']], h['median_hours'] or 0,
                                   -h['timed'], h['name'].casefold()))
    return candidates[:3]


def decorate(packets):
    """For every open issue, refresh independent routing and possible duplicate lists."""
    entries = [_Entry(p) for p in packets]
    by_term = defaultdict(set)
    seen = defaultdict(int)
    for entry in entries:
        for word in entry.words:
            seen[entry.project, word] += 1
    for entry in entries:
        # Weighted words belong to a few known subjects. Other subjects are found through the
        # same headline, or through their own words unless most tickets in the project use them.
        if entry.headline:
            by_term[entry.project, '\n' + entry.headline].add(entry)
        for word in entry.words:
            if sim._weight(word) >= 2 or seen[entry.project, word] <= max(20, len(entries) // 2):
                by_term[entry.project, word].add(entry)
    for target in entries:
        if target.status != 'open' or not target.created:
            continue
        pool = {item for term in [*target.words, '\n' + target.headline]
                for item in by_term.get((target.project, term), ())}
        duplicates, history = [], []
        for other in pool:
            if target.key == other.key or not other.created:
                continue
            if other.status == 'resolved' and (not other.done or other.done >= target.created
                                                or other.created > other.done):
                continue
            common = target.words & other.words
            if len(common) < 2 or not _in_scope(target, other):
                continue
            if target.topics and other.topics and target.topics.isdisjoint(other.topics):
                continue
            reason = _duplicate(target, other, common)
            if reason:
                duplicates.append((other.status == 'open', bool(target.ids), other.created, other.key,
                                   dict(key=other.key, title=other.title, reason=reason, status=other.status)))
            known = ((target.topics & other.topics or target.ids & other.ids)
                     and (target.symptoms & other.symptoms or target.mechanisms & other.mechanisms
                          or target.ids & other.ids))
            # Outside the weighted vocabulary, the same headline or mostly the same wording is the evidence.
            alike = (bool(target.headline) and target.headline == other.headline
                     or (len(common) >= 4 and len(common) >= 0.6 * len(target.words | other.words)))
            if (other.status == 'resolved' and not other.info.get('exclude')
                    and sum(sim._weight(t) for t in common) >= 4 and (known or alike)
                    and not (target.symptoms and other.symptoms and target.symptoms.isdisjoint(other.symptoms))):
                history.append(other)
        focus = target.packet['focus']
        if '_routing' in target.packet:
            focus['handlers'] = _recommend(history)
        if duplicates or '_routing' in target.packet or 'duplicates' in focus:
            focus['duplicates'] = [x[-1] for x in sorted(duplicates, reverse=True)[:3]]
    return packets
