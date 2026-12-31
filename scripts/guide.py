"""Local, evidence-grounded prompts. No transport, persistence, approval or Jira writes."""
from collections import Counter, defaultdict
import re
import unicodedata

import editor
import knowledge as kb
import similarity as sim


_KEY = re.compile(r'(?i)(?<![a-z0-9_])[a-z][a-z0-9_]{0,31}-[1-9][0-9]*(?![a-z0-9_])')
_BUNDLE = re.compile(r'(?i)bundl|parent (?:cost|part|assembly)|\bbom\b|上级部件|父件|合并成本|捆绑|重复计费')
_RELEASE = re.compile(r'(?i)\b(?:release|cut-?off|batch)\b|发布|截止|批次')
_DECISION = re.compile(r'(?i)\b(?:approve|apply|publish|reject|assign|close|delete|execute)\b|批准|直接发布|执行|指派|关闭工单|删除')
_ZH = re.compile(r'[\u3400-\u9fff]')
_CHECK = re.compile(r'(?i)(instructions?|verification|next check|操作指引|操作说明|指引|指令|验证|下一步检查)\s*[:：]\s*(.+)')
_TERM = re.compile(r'[a-zA-Z0-9]+(?:[-_.][a-zA-Z0-9]+)*|[\u3400-\u9fff]+')
_SCOPE_LABELS = set('only for the in and of market system environment sku product model component part material quote'.split())
_EXCLUSION = re.compile(r'(?i)\b(?:not|except|excluding|exclude|without|unless)\b|排除|除外|不含|不适用')


def _tr(lang):
    return lambda en, zh: zh if str(lang).lower().startswith('zh') else en


def _text(ticket):
    return ' '.join([ticket['title'], ticket.get('summary', '')] +
                    [e['text'] for e in ticket.get('evidence', [])])


def _fields(text, names):
    for line in text.splitlines():
        match = kb.ATTR.fullmatch(line.strip().lstrip('-* '))
        if match and match[1].lower() in names:
            yield match[2]


def _field(text, names):
    return next(_fields(text, names), '')


def _terms(text):
    return _TERM.findall(unicodedata.normalize('NFKC', text))


def _qualifiers(restriction, text):
    """Keep literal scope terms that the market/system parser doesn't recognize.

    IDs in checks are constraints too. IDs in the historical symptom alone are
    examples, so a reviewer can still publish a general diagnostic procedure.
    """
    restriction = re.sub(r'仅适用于|仅限|仅适用|型号|物料号|料号|组件编号', ' ', restriction)
    required = {s.casefold() for s in _terms(restriction)
                if s.casefold() not in _SCOPE_LABELS and not any(editor._scope(s).values())}
    for line in text.splitlines():
        check = _CHECK.fullmatch(line.strip().lstrip('-* '))
        if check:
            required.update(s.casefold() for s in _terms(check[2])
                            if any(c.isalpha() for c in s) and any(c.isdigit() for c in s))
    return required


class _Prepared:
    """Scoped to one authorized snapshot. Discard after preparing the ticket views."""
    def __init__(self, tickets, wiki):
        self.rows = {}
        self.symptoms = {}
        self.postings = defaultdict(list)
        archive = {c['key']: c for c in tickets if c['status'] == 'resolved'}
        for rule in wiki:
            key = rule['key']
            if (key not in archive or not rule.get('text') or rule.get('stale')
                    or rule.get('status', 'applied') != 'applied'):
                continue
            restrictions = set(_fields(rule['text'], {'scope', '范围'}))
            restriction = next(iter(restrictions), '')
            # Conflicting scope lines and exclusions need human interpretation.
            if len(restrictions) > 1 or _EXCLUSION.search(restriction):
                continue
            source = _text(archive[key])
            original = editor._scope(source)
            declared = editor._scope(restriction)
            scope = {k: declared[k] or values for k, values in original.items()}
            words, _ = sim._features(rule['title'] + ' ' + source)
            self.rows[key] = (rule, scope, words, _qualifiers(restriction, rule['text']))
            self.symptoms[key] = editor.words(_seen(archive[key]))
            for term in words - sim._SYSTEM - sim._ENV:
                self.postings[term].append(key)
        # Resolved tickets that record a cause. They can be leads for a new ticket with the same symptom.
        self.cases = []
        for key, case in archive.items():
            cause = _stated(case, ('Root cause', 'Finding'))
            if cause and not case.get('excluded_resolution'):
                self.cases.append((key, editor.words(_seen(case)), editor._scope(_text(case)),
                                   cause, _stated(case, ('Verification',)), editor.words(cause)))


def prepare(tickets, wiki):
    """Build once per refresh or use plain lists when advising a single ticket."""
    return wiki if isinstance(wiki, _Prepared) else _Prepared(tickets, wiki)


def _stated(ticket, fields):
    """The first statement a ticket records under one of these fields, without its label."""
    return next((e['text'].partition(': ')[2] for e in ticket.get('evidence', []) if e.get('field') in fields), '')


def _seen(ticket):
    return ticket['title'] + ' ' + _stated(ticket, ('Symptom',))


def _leads(ticket, tickets, wiki, guidance=()):
    """Different causes that earlier resolved tickets record for the same symptom, each with its recorded check.

    Ticket notes are not reviewed. They are leads for the analyst, never guidance.
    A cause already covered by approved guidance for this ticket is left out.
    """
    index = prepare(tickets, wiki)
    skip = {rule['key'] for rule in guidance} | {ticket['key']}
    project = ticket['key'].partition('-')[0]
    linked = [hit['key'] for hit in ticket.get('similar', [])]
    seen, scope = editor.words(_seen(ticket)), editor._scope(_text(ticket))
    ranked = []
    for key, symptom, limits, cause, check, wording in index.cases:
        if key in skip or key.partition('-')[0] != project or editor._apart(scope, limits):
            continue
        jaccard, contained, shared = editor.overlap(seen, symptom)
        if key in linked or jaccard >= 0.35 or (contained >= 0.6 and len(shared) >= 3):
            ranked.append(((key not in linked, linked.index(key) if key in linked else 0, -jaccard, key),
                           key, cause, check, wording))
    found, known = [], []
    for _, key, cause, check, wording in sorted(ranked):
        if not any(editor.tier(wording, other)[0] in ('same', 'close') for other in known):
            found.append((key, cause, check))
            known.append(wording)
            if len(found) == 12:
                break
    return found


def _applicable(ticket, tickets, wiki):
    """Require a visible resolved source and respect the scope of the approved rule."""
    index = prepare(tickets, wiki)
    linked = {hit['key'] for hit in ticket.get('similar', [])}
    text = _text(ticket)
    scope = editor._scope(text)
    terms = {s.casefold() for s in _terms(text)}
    project = ticket['key'].partition('-')[0]
    words, _ = sim._features(text)
    seen = editor.words(_seen(ticket))
    overlap = Counter(k for term in words for k in index.postings.get(term, ()))
    pool = {k for k, n in overlap.items() if n >= 3} | (linked & index.rows.keys())
    ranked = []
    for key in pool - {ticket['key']}:
        rule, prior, other, required = index.rows[key]
        if key.partition('-')[0] != project or not required.issubset(terms):
            continue
        # A known restriction cannot be assumed to hold on an unspecified target.
        if any(v and (not scope[k] or not scope[k].issubset(v)) for k, v in prior.items()):
            continue
        evidence = (words & other) - sim._SYSTEM - sim._ENV
        weight = sum(sim._weight(w) for w in evidence)
        # The weights favour a known vocabulary. In any other subject an approved page would stop
        # reaching new tickets once it fell out of the three closest matches. The same symptom is enough.
        jaccard, contained, shared = editor.overlap(seen, index.symptoms[key])
        same_symptom = jaccard >= 0.6 or (contained >= 0.8 and len(shared) >= 4)
        if key not in linked and not same_symptom and (weight < 8 or not evidence & (sim._TOPIC | sim._MECHANISM)):
            continue
        if words & sim._TOPIC and other & sim._TOPIC and not evidence & sim._TOPIC:
            continue
        ranked.append(((key in linked, weight, key), rule))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [{k: r[k] for k in ('key', 'title', 'text', 'version')} for _, r in ranked[:3]]


def _steps(ticket, guidance, lang, leads=()):
    t = _tr(lang)
    text = _text(ticket)
    words, _ = sim._features(text)
    steps = []
    if ticket.get('duplicates'):
        key = ticket['duplicates'][0]['key']
        steps.append(t(f'Compare {key} with this report. Check the affected object, scope and time before treating them as one incident.',
                       f'先对照 {key}，核实受影响对象、范围和发生时间，再判断是否为同一事件。'))
    for rule in guidance:
        ref = f"{rule['key']} v{rule['version']}"
        # Preserve the order and wording of each approved check, even when its
        # label repeats or a different matched page has already supplied one.
        checks = [line.strip().lstrip('-* ') for line in rule['text'].splitlines()]
        checks = [line for line in checks if _CHECK.fullmatch(line)]
        if checks:
            steps.extend(t(f'Approved guidance · {ref} — {line}',
                           f'已审核指引 · {ref} — {line}') for line in checks)
        else:
            steps.append(t(f'Check the scope of the approved note from {ref}.',
                           f'核对已审核的 {ref} 笔记是否适用于本工单。'))
    if words & {'cost', 'price', 'pricing'} and (words & {'component', 'bom'} or _BUNDLE.search(text)):
        steps.extend([
            t('Match the exact configuration and market to the release log. Did the completed release include this component?',
              '按具体配置和市场查发布日志。已完成的批次是否包含该组件？'),
            t('Compare the parent assembly and standalone costs in the bill of materials. A bundled amount could be counted twice.',
              '对照物料清单中的上级部件成本和单项成本，避免重复计入已合并的成本。'),
        ])
    elif 'permission' in words:
        steps.append(t('Compare the affected role and environment with the documented access requirements. Confirm the exact denied action.',
                       '对比受影响角色、环境及访问要求，核实具体被拒绝的操作。'))
    elif words & {'sync', 'import', 'upload', 'release', 'feed', 'replication'}:
        steps.append(t('Trace one affected ID from the source through the last successful batch. Where does it first disappear?',
                       '选取一条受影响记录，从源头追踪至最近成功的批次，找出首次缺失的位置。'))
    elif words & {'price', 'pricing', 'cost', 'currency', 'validity'}:
        steps.append(t('Compare the effective date, currency, market and exact item with the source quote.',
                       '对照原报价核实生效日期、币种、市场及具体物料。'))
    else:
        steps.append(t('Collect one affected example, its timestamp and environment. Compare expected and observed results with a working example.',
                       '收集一个受影响的实例、时间和环境，并对照正常实例核实预期与实际结果。'))
    if len(leads) >= 2:
        # One earlier ticket anchors the analyst on one explanation. Show the recorded causes instead.
        more = len(leads) > 3
        steps.append(t(f'Earlier tickets with this symptom record {len(leads)} different causes. '
                       + ('The three closest are listed. ' if more else '') + 'Find out which one applies before you act.',
                       f'相同现象的历史工单记录了 {len(leads)} 种不同原因。' + ('以下列出最接近的三种。' if more else '')
                       + '处理前请先确认属于哪一种。'))
        steps.extend(t(f'Lead · {key} — {cause}' + (f' Recorded check: {check}' if check else ''),
                       f'线索 · {key} — {cause}' + (f' 记录的核查：{check}' if check else ''))
                     for key, cause, check in leads[:3])
    elif ticket.get('similar') and not guidance:
        key = ticket['similar'][0]['key']
        steps.append(t(f'Use {key} as a lead only. Check which observation would rule out its explanation here.',
                       f'{key} 仅供参考。找出能排除该历史原因的证据。'))
    steps.append(t('Record the outcome of the check. If the evidence conflicts, request a senior review before recommending a change.',
                   '记录验证结果。若证据冲突，请先交高级工程师审核，再提出修改建议。'))
    return steps


def advise(ticket, tickets, wiki, lang='en'):
    """Return guidance from the current approved page separately from diagnostic hypotheses."""
    wiki = prepare(tickets, wiki)
    guidance = _applicable(ticket, tickets, wiki)
    return dict(steps=_steps(ticket, guidance, lang, _leads(ticket, tickets, wiki, guidance)), guidance=guidance)


def _sources(ticket, tickets, question, t):
    keys = kb.uniq(s.upper() for s in _KEY.findall(question)) or [ticket['key']]
    by_key = {c['key']: c for c in tickets}
    out = []
    for key in keys[:4]:
        row = by_key.get(key)
        if not row:
            out.append(t(f'{key} is outside this snapshot.', f'当前快照中未找到 {key}。'))
            continue
        out.append(f"{key} · {row.get('date', '')} · {row['title']}")
        excerpts = row.get('evidence', [])
        if excerpts:
            out.extend(f"  L{e['line']}  “{e.get('original',e['text'])}”" for e in excerpts[:5])
        elif row.get('summary'):
            out.append(t('Summary only — ', '仅有摘要 — ') + row['summary'])
    out.append(t('These are saved excerpts. Check the original issue in Jira for later changes.',
                 '以上来自已保存的工单摘录。请打开 Jira 原工单核实后续更新。'))
    return '\n'.join(out)


def _assignment(ticket, t):
    out = []
    for h in ticket.get('handlers', []):
        label = {'worklog': t('issue worklog', '工单总登记工时'),
                 'elapsed': t('creation to resolution', '创建至解决时长')}.get(h['metric'])
        metric = t('time unavailable', '无时长数据')
        if label and h.get('timed') and h.get('median_hours') is not None:
            metric = t(f"median {label} {h['median_hours']:g} h across {h['timed']} tickets",
                       f"{label}中位数为 {h['median_hours']:g} 小时，共 {h['timed']} 张工单")
        out.append(f"{h['name']} — " + t(f"{h['count']} related cases", f"{h['count']} 张相关工单") +
                   ' · ' + metric + ' · ' + ', '.join(h['keys']))
    if not out:
        return t('No reliable handler history. Check the current duty roster and assign manually.',
                 '缺少可靠的经办历史。请核对值班表后手动分配。')
    out.append(t('Suggestions only. Ticket times can include waits or other contributors. Confirm availability and assign manually in Jira.',
                 '仅供参考。工单时长可能包含等待时间或其他人员的投入。请确认值班情况后在 Jira 手动分配。'))
    return '\n'.join(out)


def investigation_answer(tickets,default_key,text,lang='en'):
    if not re.search(r'(?i)\b(?:rca|root cause|resolution|resolved by|how was .*fixed|what fixed|conversation|comments?|discussion|verification|what was done)\b|根因|解决方案|处理方法|评论|沟通记录|对话|如何解决|怎么处理|排查记录',text):
        return None
    t=_tr(lang)
    key=next((s.upper() for s in _KEY.findall(text) if s.upper().partition('-')[0]==default_key.partition('-')[0]),default_key)
    target=next((r for r in tickets if r['key']==key),None)
    if target is None:
        return t('That issue is outside this snapshot.','当前快照中没有该工单。')
    inv=target.get('investigation',{})
    out=[key+' · '+t('Reported evidence. Check the original issue.','工单记录，请核对原文。')]
    for field,heading in [('cause',t('Root cause','根因')),('resolution',t('Resolution','处理方法')),('verification',t('Verification','验证'))]:
        values=inv.get(field,[])
        if values:
            out.extend('L'+str(e['line'])+' · '+e['text'] for e in values)
        else:
            out.append(heading+' — '+t('no explicit statement','未明确记录'))
    if re.search(r'(?i)comment|discussion|conversation|thread|讨论|评论|对话|沟通记录|排查记录',text):
        out.append(t('Selected Jira comments','Jira 评论摘录'))
        out.extend((e['date']+' ' if e['date'] else '')+'L'+str(e['line'])+' · '+e['text'] for e in inv.get('thread',[]))
    if inv.get('coverage')=='disabled':
        out.append(t('Comment import is disabled.','未启用评论导入。'))
    elif inv.get('coverage')=='partial':
        out.append(t('Only part of the discussion was available.','仅获取了部分评论。'))
    return '\n'.join(out)


def answer(ticket, tickets, text, lang='en'):
    """Retrieve the relevant evidence for a question without changing the case."""
    t = _tr(lang)
    q = text.casefold().strip()
    visible = {c['key']: c for c in tickets}
    if re.search(r'\b(?:sources?|cite|citation|original|evidence|where from)\b|原文|出处|来源|证据', q):
        return _sources(ticket, tickets, text, t)
    investigation=investigation_answer(tickets,ticket['key'],text,lang)
    if investigation:
        return investigation
    if re.search(r'\b(?:assign\w*|route|routing|handler\w*|who|median|time spent)\b|分配|指派|转给|经办|谁|工时|耗时', q):
        ids = [key.upper() for key in _KEY.findall(text)]
        target = visible.get(ids[0]) if ids else ticket
        if not target:
            return t('That issue is outside this snapshot.', '当前快照中未找到该工单。')
        if target['status'] == 'resolved':
            name = target.get('handler')
            if not name:
                return t('No assignee record is available for this case.', '该工单没有可用的经办人信息。')
            return t(f"{name} was the recorded assignee of {target['key']}. Confirm current availability before routing.",
                     f"{target['key']} 的记录经办人为 {name}，分派前请核实当前值班情况。")
        return _assignment(target, t)
    if re.search(r'\b(?:duplicat\w*|same incident)\b|重复|同一事件', q):
        options = [d['key'] + ' — ' + d['reason'] for d in ticket.get('duplicates', []) if d['key'] in visible]
        if not options:
            return t('No strong duplicate candidate in the current window. Compare identifiers and timestamps manually.',
                     '当前范围内没有明确的重复候选。请手动核对标识及时间。')
        return '\n'.join(options + [t('Compare identifiers, market and time. No ticket was merged or closed.',
                                       '请核实标识、市场及时间。系统没有合并或关闭任何工单。')])
    if re.search(r'\b(?:similar|past|prior|related|histor\w*|references?)\b|相似|历史|类似|相关工单|参考', q):
        options = []
        for match in ticket.get('similar', []):
            row = visible.get(match['key'])
            if row:
                line = row['key'] + ' — ' + row['title'] + ' · ' + ', '.join(match['matched'])
                if match.get('differences'):
                    line += '\n' + t('Check differences — ', '请核对差异 — ') + ' / '.join(match['differences'])
                options.append(line)
        return '\n'.join(options) or t('No strong earlier match. Ask for a reproducible example.',
                                        '没有足够相似的历史工单。请提供可复现的例子。')
    index = prepare(tickets, ticket.get('guidance', []))
    approved = _applicable(ticket, tickets, index)
    leads = _leads(ticket, tickets, index, approved)
    if re.search(r'\b(?:wiki|kb|knowledge|approved|policy|sop)\b|知识库|已审核|规则', q):
        return '\n'.join(f"{r['key']} v{r['version']} — {r['text']}" for r in approved) or t(
            'No approved rule matches this scope. Use the checks below as investigation leads only.',
            '没有已审核且适用的规则。以下为排查建议。') + '\n' + '\n'.join(_steps(ticket, [], lang, leads))
    if any(k.upper() in visible or k.upper().partition('-')[0]==ticket['key'].partition('-')[0] for k in _KEY.findall(text)):
        return _sources(ticket, tickets, text, t)
    # An explicit observation can narrow the investigation. It cannot establish
    # policy, approve an entry, or resolve the issue.
    if re.search(r'(?i)component|assembly|quote|组件|报价|部件', _text(ticket)):
        followup = ''
        if re.search(r'(?:not (?:in|included in)|missing from|absent from) (?:the )?release|发布清单中没有|未包含在发布', q):
            followup = t('Compare the import timestamp with the release cutoff and the next completed manifest. Which batch first lists the component?',
                         '比较导入时间与发布截止时间，查下一次完成的发布清单。该组件首次出现在什么批次？')
        elif re.search(r'not bundled|parent (?:does not|doesn.t) include|上级未包含|未计入上级',q):
            followup = t('Check the effective date and mapping for the exact component in the released configuration. Which source first loses the amount?',
                         '检查已发布配置中的组件映射与生效日期。成本最先在哪个环节消失？')
        elif re.search(r'parent (?:already )?(?:includes|covers)|(?:confirmed|is) bundled|已计入上级|上级已包含',q):
            followup = t('Reconcile the parent total with the bill of materials. Does it already include that amount exactly once? Record the lines before suggesting a separate charge.',
                         '将上级部件总额与物料清单核对。该金额是否已计入一次？建议单独计费前请记录相关行。')
        elif re.search(r'release (?:log |manifest )?(?:includes|confirmed)|release (?:was |is )?verified|发布清单已包含|已确认发布',q):
            followup = t('Compare the parent line with the bill of materials. Is the missing amount already bundled into the same configuration?',
                         '对比上级部件与物料清单。缺少的金额是否已包含在同一配置的上级成本中？')
        if followup:
            cited = [step for step in _steps(ticket,approved,lang) if any(
                     f"{r['key']} v{r['version']}" in step for r in approved)]
            return '\n'.join([t('Suggested next check based on your observation — ', '根据刚才提供的情况，')+followup]+cited)
    steps = _steps(ticket, approved, lang, leads)
    if _BUNDLE.search(q) or _RELEASE.search(q):
        focus = _BUNDLE if _BUNDLE.search(q) else _RELEASE
        steps.sort(key=lambda step: not focus.search(step))
    if re.search(r'\b(?:first|start)\b|优先|首先|第一步', q):
        return steps[0] + t(' What did you find?', ' 查到了什么？')
    heading = t('Suggested checks. Confirm the cause with this ticket’s evidence.',
                '以下为建议的排查步骤，请根据本工单的证据确认原因。')
    return heading + '\n' + '\n'.join(f'{i}. {step}' for i, step in enumerate(steps, 1))


def discuss(draft, ticket, text, lang='en'):
    """Explain what still needs a decision. The feedback thread itself is stored by the caller."""
    t = _tr(lang)
    context = text.strip() or draft['text']
    issues = [str(i) for i in draft.get('issues', [])]
    preferred = None
    if re.search(r'(?i)what changed|show (?:the )?diff|before and after|改了什么|前后差异',context):
        before = (draft.get('before') or '').splitlines()
        after = draft['text'].splitlines()
        removed = [s for s in before if s.strip() and s not in after]
        added = [s for s in after if s.strip() and s not in before]
        response = '\n'.join(['− ' + line for line in removed] + ['+ ' + line for line in added])
        if not response:
            response = t('No wording change is visible.', '未发现措辞变化。')
    elif _BUNDLE.search(context):
        preferred = _BUNDLE
        response = t('A separate price could duplicate a cost in the parent assembly. Which BOM entry confirms whether it is bundled?',
                     '单独报价可能重复计入上级部件已有的成本。哪一条物料清单记录能说明成本是否已合并？')
    elif _RELEASE.search(context):
        preferred = _RELEASE
        response = t('Which release log entry confirms the component was included? Record that check before recommending a correction.',
                     '哪条发布日志能证明本批次已包含该组件？建议先写明验证步骤，再提出修正建议。')
    elif re.search(r'(?i)scope|country|market|region|范围|市场|地区|国家',context):
        response = t('Which market, system and effective dates does the evidence cover? Keep different markets as separate exceptions.',
                     '证据覆盖哪个市场、系统和生效日期？不同市场的例外应分开记录。')
    elif re.search(r'(?i)\b(?:source|proof|evidence|verify|disagree|wrong|cause|incorrect)\b|原文|证据|根因|不同意|错误',context):
        preferred = re.compile(r'(?i)cause|resolution|fix|verification|验证|根因|处理方法')
        result = _field(draft['text'], editor.CAUSE | editor.FIX)
        response = (t(f'The draft says “{result}”. ', f'草稿写道“{result}”。') if result else '') + t(
            'Which original observation confirms that conclusion, and which exception would change it?',
            '哪条原始记录能证实结论？出现什么例外会改变判断？')
    elif issues:
        response = t('Which observation or exception would resolve this concern? ', '哪项观察结果或例外条件能消除以下疑问？') + issues[0]
    else:
        response = t('Which line needs to change, and what did the source show? Suggest exact wording or add a verification step.',
                     '哪一行需要修改？原工单能证明什么？请提供准确措辞或补充验证步骤。')
    key = ticket['key']
    if preferred and ticket.get('evidence'):
        evidence = ticket['evidence']
        fact = next((e for e in evidence if preferred.search(e['text'])), evidence[0])
        response = t('Recorded excerpt', '记录摘录') + f" L{fact['line']} “{fact['text']}”\n" + response
    return f"{key} · " + response + t(' Feedback only. The proposal is unchanged.', ' 仅讨论意见，草稿未修改。')


def rewrite(draft, ticket, text, lang='en'):
    """Return an inspectable draft edit. No decision can be made through the prompt."""
    t = _tr(lang)
    original = draft['text']
    prompt = text.strip()
    help_text = t('No change. Try “Add instruction: Verify the release log.” or “Replace: old -> new”, or edit the draft directly.',
                  '草稿未修改。可输入“操作指引：核对发布日志。”或“替换：原文 -> 新文”，也可直接编辑。')
    if (not prompt or len(prompt) > 1000 or len(prompt.splitlines()) != 1 or kb.SKIP.search(prompt)
            or _DECISION.search(prompt)):
        return original, help_text
    swap = re.fullmatch(r'(?i)(?:replace|替换)\s*[:：]\s*(.+?)\s*(?:->|→)\s*(.+)', prompt)
    if swap:
        old, new = (s.strip() for s in swap.groups())
        if not old or not new or original.count(old) != 1 or re.search('->|→', new):
            return original, t('Select one exact, unique passage to replace.', '请指定一段唯一且完全匹配的原文。')
        result = original.replace(old, new, 1)
    else:
        instruction = re.fullmatch(r'(?i)((?:add\s+)?instructions?|(?:添加|补充|新增)?操作指引)\s*[:：]\s*(.+)', prompt)
        add = re.fullmatch(r'(?i)(?:add|append|补充|添加|新增)\s*[:：]\s*(.+)', prompt)
        if instruction:
            addition = ('操作指引：' if _ZH.search(instruction[1]) else 'Instruction: ') + instruction[2].strip()
        elif add:
            addition = add[1].strip()
        elif (re.search(r'(?i)\b(?:add|include|insert|require)\b|补充|添加|加入|加上|增加', prompt)
              and not re.search(r"(?i)\b(?:not|never|don.t|skip|remove|without)\b|不要|无需|不用|忽略|跳过|[?？]", prompt)):
            zh = bool(_ZH.search(prompt))
            checks = []
            if _RELEASE.search(prompt):
                checks.append('核实发布日志中已包含该组件。' if zh else 'Confirm the release log includes this component.')
            if _BUNDLE.search(prompt):
                checks.append('核对物料清单，确认组件成本是否已计入上级部件。' if zh else
                              'Check the bill of materials for a component cost already bundled with the parent assembly.')
            if not checks:
                return original, help_text
            addition = ' '.join(checks)
        else:
            return original, help_text
        if not (kb.ATTR.fullmatch(addition) or _CHECK.fullmatch(addition)):
            addition = ('验证：' if _ZH.search(addition) else 'Verification: ') + addition
        if addition.casefold() in original.casefold():
            return original, t('That wording is already present.', '已有相同表述。')
        result = original.rstrip() + '\n' + addition
    if result == original:
        return original, help_text
    return result, t('Draft revised. Check the exact change and source before making a fresh decision.',
                     '已修改草稿，请核对具体差异及原文后重新审核。')
