"""Explainable, local retrieval of earlier incidents. Overlap is not a diagnosis."""
from collections import defaultdict
from datetime import datetime, timezone
import re
import unicodedata


# Normalize only the search features. Source text and titles keep their wording.
_ZH = {
    "渠道价":"channel price", "标价":"list price", "目录价":"list price",
    "价格日期":"pricedate", "定价日期":"pricedate", "定价":"price", "价格":"price",
    "成本":"cost", "组件":"component", "零件":"component", "物料":"material",
    "报价":"quote", "订单":"order", "利润率":"margin", "毛利":"margin",
    "权限":"permission", "刷新":"refresh", "同步":"sync", "导入":"import",
    "导出":"export", "上传":"upload", "分发":"release", "发布":"release",
    "历史":"historical", "当日":"same-day", "截止":"cutoff", "有效期":"validity",
    "保修":"warranty", "合并":"consolidation", "映射":"mapping", "缓存":"cache",
    "重复":"duplicate", "缺失":"missing", "丢失":"missing", "未显示":"missing",
    "没有":"missing", "为空":"missing", "不存在":"missing", "不一致":"mismatch",
    "差异":"mismatch", "超时":"timeout", "失败":"failure", "过期":"expired",
    "接口":"api", "数据库":"database", "负数":"negative", "延迟":"delayed",
    "生产环境":"prod", "马来西亚":"MY", "新加坡":"SG", "印度":"IN",
}
_CHINESE = re.compile("|".join(sorted(_ZH, key=len, reverse=True)))
_EQUIV = {
    "prices":"price", "pricing":"price", "costs":"cost", "costing":"cost",
    "parts":"component", "components":"component", "quotes":"quote",
    "orders":"order", "materials":"material", "permissions":"permission",
    "absent":"missing", "blank":"missing", "empty":"missing", "omitted":"missing",
    "unavailable":"missing", "duplicates":"duplicate", "duplicated":"duplicate",
    "failed":"failure", "fails":"failure", "failing":"failure", "expired":"expired",
    "discrepancy":"mismatch", "inconsistent":"mismatch", "different":"mismatch",
    "consolidated":"consolidation", "merged":"consolidation",
    "synchronization":"sync", "synchronized":"sync", "synced":"sync",
    "uploaded":"upload", "exported":"export", "imported":"import", "mapped":"mapping",
    "refreshed":"refresh", "released":"release", "production":"prod",
}
_SYSTEM = set("erp crm pim oms pos wms scm bi".split())
_ENV = set("prod uat sit dev staging".split())
_TOPIC = set("cost price quote component material margin order sku bom catalog warehouse product "
             "channel feed shipment invoice account database inventory list discount payment".split())
_SYMPTOM = set("missing mismatch failure duplicate negative stale delayed timeout "
               "expired rejected blocked invalid".split())
_MECHANISM = set("bake cutoff release sync refresh import export upload api cache permission "
                 "mapping fallback consolidation warranty validity historical pricedate same-day "
                 "reconciliation delegation replication currency tax migration".split())
_MARKET = re.compile(r"(?<![A-Za-z0-9])(?:MY|SG|IN|JP|TW|CN|KR|VN|TH|ID|HK|BR|AR|ES|FR|GB|DE|"
                     r"US|CA|AU|NZ|EMEA|APAC|LATAM|[A-Z]{2}[0-9]{2})(?![A-Za-z0-9])")
_KEY = re.compile(r"(?i)(?<![a-z0-9])(?:[a-z]{2,12}-[0-9]+|(?:req|inc[a-z]{0,4}|wo[a-z]{0,4})[0-9]{8,20})(?![a-z0-9])")
_TOKEN = re.compile(r"[a-z0-9]+(?:[_.-][a-z0-9]+)*")
_GENERIC = set("this that these those your from could please would should about after before "
               "also message issue incident support updated resolved attached regards "
               "thanks thank hello team check under problem error request ticket urgent "
               "report reported unable need system reply case example information details "
               "today still there have been when which with while will does test change "
               "attachment change review action required help using only confirmed user "
               "service data value cause finding field verification contact update".split())


def _features(raw):
    s = unicodedata.normalize("NFKC", raw or "")
    s = re.sub(r"(?i)https?://\S+|\S+@\S+|\[\w+ omitted\]", " ", s)
    s = _KEY.sub(" ", _CHINESE.sub(lambda m: " " + _ZH[m[0]] + " ", s))
    markets = set(_MARKET.findall(s))
    s = re.sub(r"\bpric(?:e|ing)[_ -]?date\b", "pricedate", s.lower())
    s = re.sub(r"\bcut[ -]off\b", "cutoff", s)
    s = re.sub(r"\bsame day\b", "same-day", s)
    s = re.sub(r"\b(?:not (?:found|shown|visible|returned|displayed)|no (?=price|cost))\b", " missing ", s)
    words = {_EQUIV.get(t, t) for t in _TOKEN.findall(s)}
    terms = words & (_TOPIC | _MECHANISM | _SYMPTOM | _SYSTEM | _ENV)
    for w in words - terms - _GENERIC:
        if 4 <= len(w) <= 64 and any(c.isalpha() for c in w) and w.upper() not in markets:
            terms.add(w)
    return terms, markets


def _stamp(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None
                else dt.astimezone(timezone.utc)), len(value) == 10
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None, False


class _Item:
    def __init__(self, row):
        self.row = row
        self.time, self.day_only = _stamp(row.get("when"))
        self.source = (row.get("source") or "").strip().casefold()
        title = row.get("title") or ""
        self.keys = {k.upper() for k in row.get("tickets") or [] if k}
        self.keys.update(k.upper() for k in _KEY.findall(self.source + " " + row["id"] + " " + title))
        self.title, _ = _features(title)
        self.words, self.markets = _features(title + " " + (row.get("text") or ""))


class _Archive:
    def __init__(self, records):
        self.index = defaultdict(list)
        for row in records:
            item = _Item(row)
            if item.time:
                for word in item.words - _ENV:
                    self.index[word].append(item)


def prepare(archive):
    """Build a temporary index for several lookups against the same records."""
    return archive if isinstance(archive, _Archive) else _Archive(archive)


def _weight(term):
    if term in _MECHANISM:
        return 4
    if term in _TOPIC or term in _SYMPTOM:
        return 2
    if term in _SYSTEM or term in _ENV:
        return 1
    if "." in term or "_" in term or any(c.isdigit() for c in term):
        return 5
    return 1


def _differences(new, past):
    notes = []
    for field, current, prior in (
        ("Environment", new.words & _ENV, past.words & _ENV),
        ("Market or sales code", new.markets, past.markets),
        ("System", new.words & _SYSTEM, past.words & _SYSTEM),
        ("Mechanism terms", new.words & _MECHANISM, past.words & _MECHANISM),
        ("Symptom terms", new.words & _SYMPTOM, past.words & _SYMPTOM),
    ):
        if current != prior and (current and prior or field == "Mechanism terms"):
            def display(values):
                return ", ".join(sorted(values)[:4]) or "unspecified"
            notes.append(f"{field} — current {display(current)}, earlier {display(prior)}")
    return notes[:3]


def similar(target, archive, limit=3):
    """Rank older distinct records. Exclude unclear chronology and weak keyword overlap.

    A date without a time cannot establish order within its own day. A date
    missing from either side cannot establish historical precedence at all.
    """
    new = _Item(target)
    if not new.time or limit <= 0:
        return []
    index = prepare(archive).index
    pool = {old for term in new.words for old in index.get(term, ())}
    ranked = []
    for old in pool:
        if old.time >= new.time or ((old.day_only or new.day_only) and old.time.date() == new.time.date()):
            continue
        if old.row["id"] == target["id"] or old.keys & new.keys or (new.source and old.source == new.source):
            continue
        hits = new.words & old.words
        core = hits - _SYSTEM - _ENV
        # Require two distinct substantive clues. A shared project, region,
        # generic failure or template greeting is insufficient.
        # The weighted vocabulary covers a few subjects. Outside it, two titles that
        # share three substantive words are a clue of the same strength.
        same_title = len(core & new.title & old.title) >= 3
        if len(core) < 2 or not (same_title or any(_weight(t) >= 2 for t in core)):
            continue
        if sum(_weight(t) for t in core) < 4:
            continue
        if (new.words & _TOPIC and old.words & _TOPIC and not hits & _TOPIC
                and not any(_weight(t) == 5 for t in core)):
            continue
        ordered = sorted(hits, key=lambda t: (-_weight(t), t))
        diff = _differences(new, old)
        strength = sum(_weight(t) for t in hits)
        strength += min(4, len(hits & new.title & old.title))
        strength += int(bool(new.markets & old.markets))
        strength -= sum(1 for universe in (_ENV, _SYSTEM, _MECHANISM)
                        if new.words & universe and old.words & universe and not hits & universe)
        status = old.row.get("status", "")
        resolved = status.lower() in {"resolved", "closed", "done"}
        ranked.append(((strength, resolved, old.time, old.row["id"]), old, ordered[:8], diff))
    results, ids, sources, keys = [], set(), set(), set()
    for _, old, matched, differences in sorted(ranked, key=lambda row: row[0], reverse=True):
        row = old.row
        if row["id"] in ids or (old.source and old.source in sources) or keys & old.keys:
            continue
        ids.add(row["id"])
        if old.source:
            sources.add(old.source)
        keys.update(old.keys)
        result = {k: row.get(k, "") for k in ("id", "title", "source", "when", "status")}
        results.append(dict(result, matched=matched, differences=differences))
        if len(results) >= limit:
            break
    return results
