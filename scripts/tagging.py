"""Local classification. Never write labels, or infer a process decision from a symptom."""
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

TOPICS=[
 ('missing-cost',r'(?i)\b(?:missing|blank|absent|unavailable|no separate)\b.{0,25}\bcost\b|\bcost\b.{0,25}\b(?:missing|absent|blank|unavailable)\b|成本.{0,10}(?:空白|为空|缺失|缺少|未显示)|(?:缺少|缺失|无单独).{0,6}成本'),
 ('pricing',r'(?i)\b(?:pricing|list price|channel price|price difference|price mismatch)\b|定价|目录价|渠道价|价格差异'),
 ('access-request',r'(?i)\b(?:permission denied|missing permission|access request|access denied)\b|权限不足|申请权限|无权访问'),
 ('release-delay',r'(?i)\b(?:missed|after|past)\b.{0,23}\b(?:cutoff|release deadline)\b|错过.{0,8}(?:截止|发布)'),
 ('bundled-cost',r'(?i)\b(?:included in|bundled (?:with|into)|consolidated into) (?:the )?parent\b|\bparent assembly\b.{0,18}\bincludes?\b|已(?:合并|计入|包含).{0,6}(?:上级|父件)'),
]
SAFE=re.compile(r'[A-Za-z0-9_\u3400-\u9fff][A-Za-z0-9_.\-\u3400-\u9fff]{0,63}')
NEG=re.compile(r"(?i)\b(?:not|never|ruled out|isn't|wasn't|no evidence of|might|maybe|possibly)\b|未确认|并非|不是|没有|排除|疑似|不属于|可能|[?？]")


def policy(home):
    path=Path(home)/'labels.json'
    if not path.exists():
        return {'rules':[],'topics':True}
    if not path.is_file() or path.is_symlink() or path.stat().st_size>150000:
        raise ValueError('Choose a small, local labels.json.')
    cfg=json.loads(path.read_text(encoding='utf-8-sig'))
    if (not isinstance(cfg,dict) or set(cfg)-{'rules','topics'} or type(cfg.get('topics',True)) is not bool
            or not isinstance(cfg.get('rules'),list) or len(cfg['rules'])>200):
        raise ValueError('Check the local label rules.')
    for rule in cfg['rules']:
        if (not isinstance(rule,dict) or set(rule)-{'name','group','all','any','except'} or
                not SAFE.fullmatch(str(rule.get('name',''))) or not isinstance(rule['name'],str) or
                not isinstance(rule.get('group',''),str) or not (rule.get('all') or rule.get('any'))):
            raise ValueError('A rule needs a label and one or more evidence terms.')
        for key in ('all','any','except'):
            values=rule.get(key,[])
            if not isinstance(values,list) or len(values)>60 or any(
                    not isinstance(value,str) or not value.strip() or len(value)>80 for value in values):
                raise ValueError('Use short, literal label terms.')
    return cfg


@lru_cache(maxsize=512)
def compiled(token):
    token=unicodedata.normalize('NFKC',token).strip()
    return re.compile(r'(?<![A-Za-z0-9_])'+re.escape(token)+r'(?![A-Za-z0-9_])',re.I)


def present(s,token):
    return compiled(token).search(s)


def classify(ticket,cfg):
    """Use source text before translation. Keep rules in local policy and tags in the view."""
    facts=[('Title',ticket['title'])]
    inv=ticket.get('investigation',{})
    for part in ('cause','resolution','verification','thread'):
        facts.extend(('L'+str(e['line']),e['text']) for e in inv.get(part,[]))
    facts.extend(('L'+str(e['line']),e['text']) for e in ticket.get('evidence',[]) if e.get('field'))
    facts.append(('Summary',ticket.get('summary','')))
    facts=[(key,unicodedata.normalize('NFKC',line)) for key,line in facts if line]
    existing={s.casefold() for s in ticket.get('jira_labels',[])}
    groups=defaultdict(dict)
    def add(name,group,hits):
        if hits:
            groups[group or name][name]=dict(name=name,source=', '.join(dict.fromkeys(k for k,v in hits)),
                                              reason=' · '.join(dict.fromkeys(v for k,v in hits))[:160])
    if cfg.get('topics',True):
        for name,pattern in TOPICS:
            for key,line in facts:
                if name in ('release-delay','bundled-cost') and (key=='Summary' or
                    key=='Title' and ticket['status']=='open'):
                    continue
                match=re.search(pattern,line)
                if match and not NEG.search(line):
                    add(name,None,[(key,match[0])])
                    break
    for rule in cfg['rules']:
        if any(present(text,t) for t in rule.get('except',[]) for _,text in facts):
            continue
        found={}
        for keyword in rule.get('all',[])+rule.get('any',[]):
            for key,line in facts:
                if (hit:=present(line,keyword)) and not NEG.search(line[:hit.start()]+' '+line[hit.end():]):
                    found[keyword]=(key,hit.group())
                    break
        if not all(k in found for k in rule.get('all',[])):
            continue
        if rule.get('any') and not any(k in found for k in rule['any']):
            continue
        add(rule['name'],rule.get('group'),list(found.values()))
    names={r['name'].casefold():r.get('group') for r in cfg['rules']}
    occupied={names[k] for k in existing if names.get(k)}
    result=[]
    for group,items in groups.items():
        if group in occupied or len(items)!=1:
            continue
        label=next(iter(items.values()))
        if label['name'].casefold() not in existing:
            result.append(label)
    return result


def answer(ticket,question,lang):
    if not re.search(r'(?i)\blabels?\b|\btags?\b|标签|打标|分类',question):
        return None
    zh=lang=='zh'
    parts=[ticket['key']+' · '+('Jira 现有标签' if zh else 'Existing Jira labels')+' — '+
           (', '.join(ticket.get('jira_labels',[])) or '—'),
           '本地自动分类，未写入 Jira。' if zh else 'Local classification only. Jira is unchanged.']
    for item in ticket.get('labels',[]):
        parts.append(item['name']+' · '+item['source']+' · '+item['reason'])
    if not ticket.get('labels'):
        parts.append('暂无其他明确标签。' if zh else 'No additional unambiguous label.')
    return '\n'.join(parts)
