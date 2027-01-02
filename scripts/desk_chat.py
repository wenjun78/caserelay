"""Compose source links from current local records and preview optional model edits."""
import re

import assistant_model
import attachments
import feedback_queue
import guide
import learning

# Prefer exact records when a dedicated lookup is available.
LOOKUP = re.compile(r'(?i)\b(?:assign\w*|route|routing|handl\w*|who|median|pricers?|labels?|tags?|'
                    r'pricing contacts?|duplicates?|comments?|sources?|original|citations?|cite|evidence|'
                    r'similar|past|history|wiki|approved|knowledge)\b|分配|指派|经办|工时|定价|标签|'
                    r'重复|相似|原文|出处|来源|证据|知识库|已审核|评论')
WIKI = re.compile(r'(?i)\b(?:wiki|kb|approved|knowledge base)\b|知识库|已审核')
SOURCES = re.compile(r'(?i)\b(?:sources?|original|citation|cite|evidence)\b|原文|出处|来源|证据')


def _wiki(state, pages, lang):
    state['answer'] = '\n\n'.join(f"{p['key']} v{p['version']} — {p['text']}" for p in pages) or (
        '暂无匹配的已发布指引。请尝试工单号或症状，或打开工单查看尚未审核的依据。' if lang=='zh' else
        'No matching published guidance. Try a ticket key or symptom, or open a ticket to check its evidence.')
    state['sources'] = [dict(kind='wiki',key=p['key'],version=p['version']) for p in pages]


def answer(config, state, payload, global_search=False):
    key = '' if global_search else payload['key']
    text = learning.clean(payload.get('text'),1500)
    lang = payload.get('lang','en')
    history = payload.get('history',[])
    state['engine'] = 'local'
    force_lookup = key and (LOOKUP.search(text) or attachments.QUESTION.search(text))
    if config and not force_lookup:
        result = assistant_model.ask(config,state,key,text,history,lang)
        if result:
            state.update(answer=result['text'],sources=result['sources'],engine='model')
            return
        state['engine'] = 'fallback'
    if global_search:
        _wiki(state,assistant_model.wiki_matches(state,text,history),lang)
        return
    by_key = {t['key']:t for t in state['tickets']}
    target = by_key[key]
    if WIKI.search(text) and not attachments.QUESTION.search(text):
        requested = {k.upper() for k in guide._KEY.findall(text)}
        pages = [p for p in target['guidance'] if not requested or p['key'] in requested]
        _wiki(state,pages,lang)
        return
    # Construct links from visible rows, never by accepting a URL from a message.
    answer = state['answer']
    cited = list(dict.fromkeys(k.upper() for k in guide._KEY.findall(answer) if k.upper() in by_key))
    state['sources'] = [dict(kind='wiki',key=w['key'],version=w['version'])
                        for w in target['guidance'] if f"{w['key']} v{w['version']}" in answer]
    for issue in (cited or [key])[:6]:
        ref = dict(kind='ticket',key=issue)
        if len(cited)==1:
            found = re.search(r'\bL(\d{1,8})\b',answer)
            if found and any(e.get('line')==int(found[1]) for e in by_key[issue]['evidence']):
                ref['line']=int(found[1])
        state['sources'].append(ref)


def incoming(home,actor,config,p):
    """Only include the analyst's own message plus an optional visible issue."""
    if p.get('category') not in feedback_queue.CATEGORIES:
        raise ValueError('Choose a feedback category.')
    text=learning.clean(p.get('text'),1500)
    if not config:
        return None
    key=p.get('key','')
    ticket=None
    if key:
        brief=learning.dispatch(home,actor,False,'brief',{'key':key})
        if p.get('as_of',brief['as_of'])!=brief['as_of']:
            raise ValueError('Refresh before sending feedback.')
        ticket=brief['ticket']
    return assistant_model.suggest(config,ticket,None,dict(text=text,category=p['category']),p.get('lang','en'))


def preview(config,state,p):
    """Preview only. A reviewer must explicitly select the wording for a new decision."""
    if not state['reviewer'] or not config:
        raise ValueError('Model preview requires a reviewer and an approved local assistant.')
    key=p.get('key')
    draft=next((d for d in state['drafts'] if d['key']==key),None)
    if not draft or draft['rev']!=p.get('rev') or draft['status'] not in ('pending','held','returned','approved'):
        raise ValueError('Refresh and select an editable draft.')
    ticket=next(t for t in state['tickets'] if t['key']==key)
    lang=p.get('lang','en')
    if 'id' in p:
        item=next((f for f in state['submissions'] if f['id']==p['id']),None)
        if not item or item.get('archived_version') or item['key']!=key or item['rev']!=p.get('item_rev') or item['status'] in ('done','declined'):
            raise ValueError('Refresh and review the current feedback first.')
        result=assistant_model.suggest(config,ticket,draft,item,lang)
        prompt='F-'+str(item['id'])
    else:
        prompt=learning.clean(p.get('text'),1000)
        result={'text':prompt,'revision':assistant_model.revise(config,ticket,draft,prompt,lang)}
        if not result['revision']:
            result=None
    if not result:
        raise ValueError('模型未返回可用建议。请手动编辑。' if lang=='zh' else
                         'No usable model suggestion. Try a more specific request or edit directly.')
    return dict(key=key,rev=draft['rev'],text=result.get('revision'),note=result['text'],prompt=prompt)
