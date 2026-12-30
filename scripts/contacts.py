"""Extract direct contact evidence from Jira notes. Standard library only."""
import re

# Restrict the grammar to known role and geography words. In particular, never
# infer a system or scope from a name or an unverified first-person statement.
_SYSTEM = re.compile(r"(?<![a-z0-9])(?:ERP|CRM|PIM|OMS|POS|WMS|SCM|BI)(?![a-z0-9])", re.I)
_SCOPE = re.compile(
    r"(?<![A-Za-z0-9])(?:MY|SG|CN|JP|AU|NZ|KR|TW|HK|TH|VN|PH|US|UK|APAC|EMEA|"
    r"LATAM|ASEAN|ANZ|APJ|NA|SEA|(?i:China|Malaysia|Singapore|Japan|India|"
    r"Australia|Global))(?![A-Za-z0-9])|(?:大中华|中国|亚太|东南亚|马来西亚|新加坡|日本|全球)区?")
_ROLE = {
    "cost": re.compile(r"\b(?:costs?|costing)\b|成本", re.I),
    "price": re.compile(r"\b(?:prices?|pricing|pricer)\b|价格|定价|报价", re.I),
    "system": re.compile(r"\bsystems?\b|系统", re.I),
}
_TITLE = r"\b(?:owner|lead|contact|point of contact|POC|PIC|focal person|focal point|focal|pricer|administrator|admin)\b|负责人|联系人|管理员|对接人|接口人"
_LINKS = re.compile(r"\b(?:the|a|an|of|in|for|on|with|at|to|as|issues?|support)\b|的|在|中|相关|问题|支持", re.I)
_UNNAMED = re.compile(
    r"\b(?:i|we|he|she|me|him|her|us|you|them|they|it|who|my|our|your|the|"
    r"please|contact|team|department|helpdesk|desk|support|owner|pricer|"
    r"maybe|perhaps|probably|apparently|possibly|can|could|would|will|might|should|someone|anyone|"
    r"group|finance|everyone|unknown|none|tbc|tba|tbd|unassigned|vacant|pending|cc|if|not|no)\b|"
    r"[我你他她谁请不非没未暂待]|对方|相关|同事|团队|部门|服务台|可能|负责|是否|或许|应该|曾经|确定|需要|建议", re.I)
_STOP = re.compile(
    r"^(?:-{2,}\s*(?:original message|forwarded message|原始邮件|转发邮件|-*$)|"
    r"begin forwarded message:|on .+ wrote:|.+写道[：:]|(?:from|发件人)\s*[：:]|"
    r"(?:best(?: regards)?|kind regards|regards|sincerely|thanks|thank you|谢谢|此致)[,!，！。]?$)", re.I)

# Accept only fully matched, explicitly named assignments or referrals.
_RULES = [(basis, re.compile(pattern, re.I)) for basis, pattern in (
    ("former", r"(?P<p>.+?) (?:am|is) no longer (?:responsible for |in charge of )?(?P<t>.+)"),
    ("former", r"(?P<p>.+?)(?:已|已经)?不再(?:担任|负责|是)(?P<t>.+)"),
    ("referral", r"(?:please |kindly )?(?:contact|reach out to|check with|ask) (?P<p>.+?) (?:for|about|regarding|on|to handle) (?P<t>.+)"),
    ("referral", r"(?:for|regarding) (?P<t>.+?), (?:please )?(?:contact|reach out to) (?P<p>.+)"),
    ("referral", r"请(?:直接)?(?:联系|找)(?P<p>.+?)(?:处理|负责|跟进|解决|对接)(?P<t>.+)"),
    ("referral", r"(?P<t>.+?)[,，]?\s*请(?:直接)?(?:联系|找)(?P<p>.+)"),
    ("explicit", r"(?P<p>.+?) (?:am |is )?(?:responsible for|in charge of|own|owns|handle|handles) (?P<t>.+)"),
    ("explicit", r"(?P<p>.+?)(?:是)?负责(?P<t>.+)"),
    ("explicit", r"(?P<t>.+?)由(?P<p>.+?)负责"),
    ("explicit", rf"(?P<t>.*?(?:{_TITLE})(?: (?:for|of|in) .+?)?)\s*(?:[:：]| is )\s*(?P<p>.+)"),
    ("explicit", rf"(?P<p>.+?)(?: am | is |['’]m |是)(?P<t>.*?(?:{_TITLE})(?: (?:for|of|in) .+)?)"),
)]


def _topic(topic):
    systems = {s.upper() for s in _SYSTEM.findall(topic)}
    scopes = set(_SCOPE.findall(topic))
    if len(systems) > 1 or len(scopes) > 1:
        return None
    topic = _SCOPE.sub(" ", _SYSTEM.sub(" ", topic))
    roles = [key for key, pattern in _ROLE.items() if pattern.search(topic)]
    if "price" in roles and "cost" in roles:
        return None
    if (not roles and not systems) or (roles == ["system"] and not systems):
        return None
    for pattern in _ROLE.values():
        topic = pattern.sub(" ", topic)
    if _LINKS.sub("", re.sub(_TITLE, " ", topic, flags=re.I)).strip(" \t-()（）"):
        return None
    return roles[0] if roles else "system", next(iter(systems), ""), next(iter(scopes), "")


def _identity(person):
    name=person.strip().strip('"')
    if not name or _UNNAMED.search(name) or _SYSTEM.search(name):
        return None
    if not re.fullmatch(r"[\u3400-\u9fff]{2,4}|[A-ZÀ-Þ][a-zA-ZÀ-ÿ’'-]+(?: [A-ZÀ-Þ][a-zA-ZÀ-ÿ’'-]+){0,3}", name):
        return None
    return name


def contacts(text):
    """Use only the named people in explicit evidence. Skip ambiguous identities."""
    results = []
    for number, raw in enumerate((text or "").splitlines(), 1):
        evidence = raw.strip()
        if not evidence or evidence.startswith(">"):
            continue
        if _STOP.search(evidence):
            break
        if len(evidence) > 240:
            continue
        line = " ".join(evidence.rstrip(".。!！").split())
        line = re.sub(r"^[-*•]\s+", "", line)
        for basis, rule in _RULES:
            found = rule.fullmatch(line)
            if not found:
                continue
            parts = found.groupdict()
            name = _identity(parts.get("p", ""))
            topic = _topic(parts["t"])
            if not name or not topic:
                continue
            role, system, scope = topic
            results.append(dict(name=name, role=role, system=system,
                                scope=scope, basis=basis, line=number, evidence=evidence))
            break
    return results
