// A local, fictional rehearsal. The private service supplies live state instead.
const relay = (() => {
  let data;
  const copy = x => JSON.parse(JSON.stringify(x));
  const checkLine=/^(?:instructions?|verification|next check|操作指引|操作说明|指引|指令|验证|下一步检查)\s*[:：]\s*\S/i;
  // Derive steps from approved pages on every render. Never mutate the stored
  // checks, so refreshing or superseding an edition cannot duplicate old lines.
  function guided(row){
    const guidance=data.wiki.filter(w=>w.key===row.key||row.similar.some(x=>x.key===w.key));
    const checks=guidance.flatMap(w=>w.text.split(/\r?\n/).map(s=>s.trim().replace(/^[-* ]+/,''))
      .filter(s=>checkLine.test(s)).map(s=>w.key+' v'+w.version+' — '+s));
    const steps=(base,label)=>{
      const list=base.slice();
      list.splice(row.duplicates.length?1:0,0,...checks.map(s=>label+' · '+s));
      return list;
    };
    return {...row,guidance,steps:steps(row.steps,'Approved guidance'),steps_zh:steps(row.steps_zh,'已审核指引')};
  }
  const pairs=/*PHRASES*/{};
  const reverse=Object.fromEntries(Object.entries(pairs).map(([en,cn])=>[cn,en]));
  function translated(s,zh,flags=new Set()){
    const book=zh?pairs:reverse;
    return String(s??'').split('\n').map(row=>{
      if(Object.hasOwn(book,row)){flags.add('translated');return book[row]}
      const field=row.match(/^([^:：]{1,22})[:：]\s*(.+)$/);
      if(field&&(Object.hasOwn(pairs,field[1])||Object.hasOwn(reverse,field[1]))){
        const label=book[field[1]]||field[1], value=translated(field[2],zh,flags);
        if(label!==field[1])flags.add('translated');
        return (label===field[1]&&value===field[2])?row:label+(zh?'：':': ')+value;
      }
      if(row&&!/^[A-Z0-9 ._-]+$/.test(row)&&zh!==/[\u3400-\u9fff]/.test(row))flags.add('unavailable');
      return row;
    }).join('\n')
  }
  const time=(r,h)=>r.date+'T'+h+':00.000Z';
  function evidence(r,field,value,h){
    const next=Math.max(0,...r.evidence.map(e=>e.line))+1;
    const text=r.nativeZh?translated(value,true):value;
    const item={text,line:next,date:time(r,h)};
    r.evidence.push({...item});r.investigation.thread.push(item);
    if(field)r.investigation[field].push(item);
    return item;
  }
  function enrich(tickets){
    const fixes=['Kept the bundled amount on the parent line.','Used the next completed release.',
      'Kept the bundled amount on the parent line.','Refreshed the quote and compared the configuration.',
      'Waited for the batch completion notice.'];
    tickets.forEach((r,i)=>{
      r.nativeZh=[1,4].includes(i);
      if(r.nativeZh){
        r.title=translated(r.title,true);r.summary=translated(r.summary,true);
        r.evidence=r.evidence.map(e=>({...e,text:translated(e.text,true)}));
      }
      r.investigation={thread:[],cause:[],resolution:[],verification:[],coverage:'selected'};
      r.jira_labels=['quote-support'];
      r.labels=[{name:'missing-cost',reason: r.nativeZh?'成本为空':'Component cost',source:r.key+' L1'}];
      if(i<2){
        evidence(r,'',i===0?'The 11:10 release lists C-018. Does Q-4821 already include its cost in the parent?':'The release is confirmed. Waiting for the parent cost breakdown.','11:18');
      }else{
        const cause=r.evidence[1].text,check=r.evidence[2].text;
        r.evidence.splice(1);
        evidence(r,'cause',cause,'09:05');
        evidence(r,'resolution','Resolution: '+fixes[i-2],'09:25');
        evidence(r,'verification',check,'09:40');
        if([2,4].includes(i))r.labels.push({name:'bundled-cost',reason:r.nativeZh?'计入上级部件':'included in parent',source:r.key+' L2'});
        if(i===3)r.labels.push({name:'release-delay',reason:'after the release cutoff',source:r.key+' L2'});
      }
    });
    return [
      ['Yuna Lim','ERP','MY','reported',[2,5],'MY ERP pricer: Yuna Lim'],
      ['Chen Wei','ERP','CN','reported',[4],'Chen Wei 负责中国 ERP 定价。'],
      ['Anika Rao','ERP','IN','reported',[3],'India ERP pricer: Anika Rao'],
      ['Nora Lee','ERP','SG','referral',[6],'Please contact Nora Lee for SG ERP pricing.'],
      ['Jules Tan','ERP','MY','former',[5],'Jules Tan is no longer the MY ERP pricer.']
    ].map(([name,system,market,status,ids,text])=>{
      const sources=ids.map(i=>{
        const r=tickets[i],line=r.evidence.length+1;
        r.evidence.push({text,line});
        return {key:r.key,line,date:r.date,text};
      });
      return {name,system,market,status,count:sources.length,last_date:sources[0].date,sources};
    });
  }
  function localized(r,zh){
    const raw=guided(r),view=copy(raw),flags=new Set();
    const tr=s=>translated(s,zh,flags);
    view.title=tr(raw.title);view.summary=tr(raw.summary);
    for(const field of ['thread','cause','resolution','verification']){
      view.investigation[field]=raw.investigation[field].map(e=>({...e,text:tr(e.text)}));
    }
    view.translation=flags.size>1?'mixed':[...flags][0]||'original';
    view.original=raw;
    view.guidance=raw.guidance.map(g=>({...g,title:tr(g.title),text:tr(g.text)}));
    view.similar=raw.similar.map(m=>({...m,differences:m.differences.map(tr)}));
    view.duplicates=raw.duplicates.map(m=>({...m,reason:tr(m.reason),title:tr(data.tickets.find(a=>a.key===m.key)?.title||m.title)}));
    for(const k of ['steps','steps_zh'])view[k]=raw[k].map(item=>{
      const sections=item.split(' — ');
      return sections.length===2?sections[0]+' — '+tr(sections[1]):tr(item);
    });
    return view;
  }
  function roleList(text,zh){
    const scopes=[['MY',/\bMY\b|malaysia|马来西亚/],['IN',/\bIN\b|india|印度/],['SG',/\bSG\b|singapore|新加坡/],['CN',/\bCN\b|china|中国/]].filter(x=>x[1].test(text)||x[1].test(text.toLowerCase()));
    if(!scopes.length&&!/pricers|list|all|名单|列表|名录|所有|全部|哪些|directory/i.test(text))scopes.push(['MY']);
    const unknown=text.replace(/\b(?:MY|IN|CN|SG|ERP|Malaysia|India|Singapore|China|pricing|contact[s]?|who|are|the|for|me|please|list|of|in|show|pricers?|all|a|is|can|give|you|owner|current|s|and|what|provide)\b|请|查看|所有|名单|定价|价格|负责人|人员|工单|联系人|列表|有|谁|的|是|印度|中国|新加坡|马来西亚|哪些|显示|给我|一份|列出|按|市场|系统|全部|负责|人|[\s.,?!？。，]/gi,'');
    const rows=data.pricers.filter(row=>!unknown&&(!scopes.length||scopes.some(([scope])=>scope===row.market)));
    const status=zh?{reported:'工单记录',referral:'仅转介',former:'已不再负责'}:{reported:'reported',referral:'referral only',former:'former'};
    if(!rows.length)return zh?'没有匹配记录。请在定价联系人目录中筛选。':'No matching evidence. Check the Pricers directory.';
    return [zh?'演示联系人，请核实当前职责。':'Fictional contacts. Verify current responsibility.',...rows.map(r=>r.name+' · '+r.market+' / '+r.system+' · '+status[r.status]+' · '+r.sources.map(x=>x.key+' L'+x.line).join(', '))].join('\n');
  }
  const handlers = [
    {name:'Mei Lin', count:3, timed:3, median_hours:1.5, metric:'worklog',keys:['OPS-125','OPS-119','OPS-115']},
    {name:'Alex Tan',count:2,timed:2,median_hours:2,metric:'worklog',keys:['OPS-104','OPS-109']}
  ];
  function setupList(tickets){
    function file(id,name,size,kind,lines){
      return {id:String(id),name,size,kind,status:'read',reason:'',excerpts:lines.map(([location,text])=>({location,text}))};
    }
    tickets.forEach((r,i)=>Object.assign(r,{
      priority:['High','Medium','High','Medium','Highest','Medium','Low'][i],
      issue_type:['Incident','Incident','Incident','Bug','Incident','Service request','Bug'][i],
      updated:r.date+(['T11:30:00Z','T10:45:00Z'][i]||'T09:00:00Z'),
      assignee:r.handler||(i===1?'Alex Tan':''),status_name:i===0?'Open':i===1?'In Progress':'Resolved',
      attachments_enabled:true,can_read_files:false,attachments:[]
    }));
    for(const r of tickets)r.created=r.date+'T07:00:00Z';
    Object.assign(tickets[0],{unassigned:true,worklog:{coverage:'complete',last_day:'2026-06-20'}});
    Object.assign(tickets[1],{status_name:'Assigned',date:'2026-06-16',created:'2026-06-16T07:00:00Z',
      updated:'2026-06-16T12:00:00Z',worklog:{coverage:'complete',last_day:null}});
    for(const line of [...tickets[1].investigation.thread,...tickets[1].evidence]){
      if(line.date)line.date=tickets[1].date+line.date.slice(10);
    }
    tickets[0].attachments=[
      file(41,'quote-screen.png',19616,'Image',[
        ['OCR 1','Quote Q-4821    Component C-018'],['OCR 2','Standalone cost    Blank'],['OCR 3','Parent total    124.00 MYR']]),
      file(42,'release-note.eml',1450,'Email',[['Body 1','The 11:10 release includes C-018 for quote Q-4821.'],['Body 2','Please check the parent amount before adding a separate cost.']]),
      file(43,'component-costs.xlsx',12128,'Spreadsheet',[['Costs!A2','C-018'],['Costs!B2','Included in parent'],['Costs!C2','124.00 MYR']])
    ];
    tickets[2].attachments=[file(44,'parent-check.pdf',21630,'PDF',[['Page 1','The bill of materials already includes the component in the parent assembly.']])];
    tickets[4].attachments=[file(45,'cost-rollup.csv',845,'Spreadsheet',[['Row 2','Parent, 124.00, MYR'],['Row 3','Component, included, MYR']])];
    tickets[6].attachments=[{...file(46,'batch-history.zip',18763,'Other',[]),status:'unsupported',reason:'Unsupported format. Open the original issue.'}];
  }
  function fileAnswer(row,text,zh){
    if(!row)return zh?'演示中没有该工单。':'No such issue in this demo.';
    const named=row.attachments.filter(f=>text.toLowerCase().includes(f.name.toLowerCase()));
    const kinds=[[/screenshots?|images?|png|ocr|图片|截图/i,'Image'],[/eml|email|邮件/i,'Email'],[/pdf/i,'PDF'],[/csv|xlsx|excel|spreadsheet|表格/i,'Spreadsheet']]
      .filter(([pattern])=>pattern.test(text)).map(([,kind])=>kind);
    const files=named.length?named:row.attachments.filter(f=>!kinds.length||kinds.includes(f.kind));
    if(!files.length)return zh?'未找到匹配的附件。':'No matching attachment is available.';
    return [row.key+' · '+(zh?'演示附件摘录，请核实原件。':'Demo file excerpts. Verify against the originals.'),
       ...files.flatMap(f=>[f.name+' · '+f.status,...(f.reason?[f.reason]:[]),...f.excerpts.map(e=>e.location+' · '+e.text)])].join('\n');
  }
  function start(){
    const title = 'Component cost missing after import';
    const entries = [
      ['OPS-143',title,'MY · ERP · Quote Q-4821. Component C-018 has no separate cost after the morning import. The release log includes it at 11:10.'],
      ['OPS-144','Blank component cost on quote Q-4821','MY · ERP · Quote Q-4821. Component C-018 cost is blank after the morning import.'],
      ['OPS-125','Component bundled with its parent','The component had no separate cost in the quote.','The parent assembly already included the component cost.','Compare the bill of materials with the parent cost before requesting a separate price.','Mei Lin',1.5],
      ['OPS-104','Import missed the release cutoff','The component was absent after the import.','The import finished after the release cutoff.','Check the first successful release after the import.','Alex Tan',3],
      ['OPS-119','Cost rolled up to the assembly','The quote showed an empty component line.','The cost was consolidated into the parent.','Reconcile the sum of parent and component costs.','Mei Lin',2],
      ['OPS-115','Component cost on a stale quote','An existing quote was missing an imported cost.','A prior quote snapshot was still displayed.','Compare a refreshed quote with the original.','Mei Lin',1],
      ['OPS-109','Late release acknowledgement','An imported component was absent from a release.','The batch had not completed.','Check the completion timestamp and release manifest.','Alex Tan',1]
    ];
    const tickets=entries.map(([key,title,summary,cause,check,handler,hours],i)=>({
      key,title,summary,status:i<2?'open':'resolved',date:'2026-06-'+String([20,20,12,5,10,8,7][i]).padStart(2,'0'),url:'',
      handler,work_hours:hours,elapsed_hours:hours?hours*4:undefined,
      similar:i<2?[{key:'OPS-125',matched:['component','cost','quote'],differences:['Parent mapping is still unconfirmed.']},{key:'OPS-104',matched:['import','release','cost'],differences:['The release already includes this component.']}]:[],
      handlers:i<2?copy(handlers):[],duplicates:i<2?[{key:entries[1-i][0],title:entries[1-i][1],reason:'Same quote Q-4821, component C-018 and missing cost.',status:'open'}]:[],
      steps:i<2?['Compare Q-4821 and C-018 with the other open ticket before repeating work.','Verify the 11:10 release includes this exact configuration.','Check whether the parent already includes C-018. Compare totals before requesting a price.']:[check],
      steps_zh:i<2?['与另一张工单核对报价单 Q-4821 和组件 C-018，避免重复排查。','确认 11:10 的发布批次包含该配置。','核对上级部件是否已包含 C-018 的成本，再决定是否需要单独报价。']:[check],
      guidance:[], evidence:[{line:1,text:summary},...(cause?[{line:2,text:'Root cause: '+cause},{line:3,text:'Verification: '+check}]:[])]
    }));
    const pricers=enrich(tickets);
    for(const row of tickets.slice(0,2))row.next_question={key:'OPS-125',
      question:'Does the parent total include this component for the same configuration?',
      question_zh:'同一配置的上级部件总额是否已含该组件？',check:'Compare the bill of materials with the parent cost.',
      alternatives:['OPS-104','OPS-115']};
    setupList(tickets);
    const prior=tickets[2];
    const wiki=[{key:prior.key,title:prior.title,version:1,text:prior.evidence[3].text}];
    data={submissions:[],demo:true,reviewer:true,actor:'Demo reviewer',as_of:'2026-06-20T11:30:00Z',tickets,wiki,pricers,drafts:[],log:[{at:'2026-06-12T09:00:00Z',actor:'Demo reviewer',key:'OPS-125',event:'applied',reason:'Confirmed the parent mapping.'}]};
  }
  start();
  return async (action,p={}) => {
    if(action==='reset')start();
    if(action==='queue')action='state';
    const t=data.tickets.find(x=>x.key===p.key), d=data.drafts.find(x=>x.key===p.key);
    const zh=p.lang==='zh',text=(p.text||'').trim(),why=(p.reason||'').trim();
    const bi=(en,cn)=>zh?cn:en;
    const log=(event,reason,actor=data.actor)=>data.log.unshift({at:new Date().toISOString(),actor,key:p.key,event,reason});
    const oldText=d?.text,now=new Date().toISOString();
    let answer,sources=[],item_id,results,replay;
    if(action==='submit_item'){
      if(!text||text.length>1500||(p.key&&!t))throw Error(bi('Check the feedback details.','请检查反馈内容。'));
      item_id=data.submissions.length+1;
      const suggestion=/source|citation|来源|引用/i.test(text)?
        bi('Open the cited article and confirm its version and source ticket. Repeat the question after correcting the link.','核对知识条目版本及原工单。修复链接后再次提问。'):
        p.category==='article'?bi('Compare the new condition with the release manifest and the original verification. Check a case where it does not apply.','根据发布清单和原始验证记录核对新条件。检查不适用的反例。'):
        bi('Reproduce the issue on a fictional ticket. Record the expected result and verify the change before rollout.','使用模拟工单复现，记录预期结果，在发布前验证修改。');
      data.submissions.unshift({id:item_id,rev:1,actor:data.actor,key:p.key,version:p.version,category:p.category,text,created:now,
        status:'new',replies:[],suggestion,engine:'checklist'});
      log('feedback received','F-'+item_id);
    }else if(action==='respond_item'){
      const f=data.submissions.find(x=>x.id===p.id);
      if(!f||f.rev!==p.rev||!why||!['new','planned','done','declined'].includes(p.status))throw Error('Check the latest feedback.');
      f.replies.push({text:why,status:p.status,at:now});f.status=p.status;f.rev++;item_id=f.id;
      log('feedback '+p.status,'F-'+f.id);data.log[0].key=f.key;
    }else if(action==='ask_all'){
      results=[];
      const match=(q,s)=>q.toLowerCase().split(/\s+/).filter(x=>x.length>1).some(x=>s.toLowerCase().includes(x));
      if(/\bsql\b|表名|数据库|workshop\./i.test(text)){
        if(/^(?:(?:sql|database|table)\s*)*(?:workshop\.(?:component_cost|release_log)|demo_catalog|数据库|表名)?\s*$/i.test(text))
          results.push({kind:'query',label:'OPS-104-release.sql · L3',db:'demo_catalog',tables:['workshop.component_cost','workshop.release_log'],keys:['OPS-104'],snippet:bi('Fictional release check. Reference only.','演示发布检查，仅供参考。'),sql:'SELECT c.component_id, r.release_id, r.completed_at\nFROM workshop.component_cost c\nJOIN workshop.release_log r ON r.market = c.market\nWHERE c.market = \'MY\' AND r.status = \'FINISHED\';'});
      }else if(/pricer|定价人/i.test(text)){
        const directory=roleList('list '+text,zh);
        for(const person of data.pricers)if(directory.includes(person.name))results.push({kind:'contact',label:person.name,snippet:[person.system,person.market,person.status].join(' · '),keys:person.sources.map(s=>s.key)});
      }else{
        for(const w of data.wiki)if(match(text,w.key+w.title+w.text+translated(w.title,true)))results.push({kind:'wiki',key:w.key,version:w.version,label:w.key+' v'+w.version,snippet:w.text});
        for(const r of data.tickets){
          for(const f of r.attachments||[]){
            const x=f.excerpts.find(x=>match(text,f.name+' '+x.text));
            if(x)results.push({kind:'file',label:r.key+' · '+f.name+' · '+x.location,key:r.key,snippet:x.text});
          }
          if(match(text,[r.key,r.title,r.summary,translated(r.title,true),translated(r.title,false)].join(' ')))results.push({kind:'ticket',key:r.key,label:r.key,snippet:r.summary});
        }
      }
      answer=results.length?bi('Fictional source matches. Verify the cited evidence.','已匹配演示依据，请核实原文。'):bi('No matching records in this demo.','演示中没有匹配记录。');
    }else if(action==='ask_wiki'){
      const match=q=>{
       const ids=q.toUpperCase().match(/OPS-\d+/g);
       const terms=(q.toLowerCase().match(/[a-z0-9]{3,}|组件|报价|上级|成本|发布|导入|核对/g)||[]).filter(x=>!['the','what','how','was','and','wiki','with','you','that','did','for','this'].includes(x));
       return data.wiki.filter(w=>{
        const s=[w.text,w.title,translated(w.title,true),translated(w.text,true)].join(' ').toLowerCase();
        return ids?ids.includes(w.key):terms.some(x=>s.includes(x));
       });
      };
      const follow=/^(where is the source|source|why|what else|show the source|依据|还有呢|原文)[?？.! ]*$/i.test(text);
      const pages=match(follow?(p.history||[]).slice(-1)[0]?.text||text:text);
      sources=pages.map(w=>({kind:'wiki',key:w.key,version:w.version}));
      answer=pages.map(w=>w.key+' v'+w.version+' — '+translated(w.text,zh)).join('\n\n')||bi('No published match. Try OPS-125.','未找到匹配条目。请尝试 OPS-125。');
    }else if(action==='ask'){
      if(/\b(attachments?|attached|files?|screenshots?|images?|png|ocr|eml|emails?|pdfs?|csv|xlsx|excel|spreadsheets?|docx|pptx|zip)\b|附件|图片|截图|邮件|表格|文档/i.test(text)){
        const id=text.match(/OPS-\d+/i)?.[0]?.toUpperCase();
        answer=fileAnswer(id?data.tickets.find(x=>x.key===id):t,text,zh);
      }
      else if(/pricers?|pricing contacts?|定价人|定价负责|价格负责|定价联系|谁负责定价|定价名单/i.test(text))answer=roleList(text,zh);
      else if(/labels?|tags?|标签|分类|打标/i.test(text))answer=[bi('Existing Jira labels','Jira 现有标签')+' · '+t.jira_labels.join(', '),bi('Local classification only','仅本地自动分类'),...t.labels.map(x=>x.name+' · '+x.reason+' · '+x.source)].join('\n');
      else if(/root cause|resolution|conversation|comments?|what fixed|how was|根因|原因|处理方法|解决方案|对话|讨论记录/i.test(text)){
        const id=text.match(/OPS-\d+/i)?.[0]?.toUpperCase();
        const ref=id?data.tickets.find(x=>x.key===id):t;
        if(!ref)answer=bi('No such issue in this demo.','演示中没有该工单。');
        else {
          const info=localized(ref,zh).investigation;
          answer=[ref.key+' · '+bi('Reported evidence','工单记录'),...info.thread.map(i=>i.date.slice(0,16)+' · L'+i.line+' '+i.text)];
          if(!info.cause.length)answer.push(bi('No confirmed root cause recorded.','未记录明确根因。'));
          if(!info.resolution.length)answer.push(bi('No resolution recorded.','未记录解决方案。'));
          answer=answer.join('\n');
        }
      }
      else if(/assign|route|handle|分配|指派|处理人/i.test(text))answer=t.handlers.length?bi('Mei Lin handled 3 similar cases. Median total work logged per issue was 1.5 hours. Check availability and assign manually in Jira.','Mei Lin 曾处理 3 张相似工单，每单登记总工时中位数为 1.5 小时。请确认人员安排并手动分配。'):bi('No routing suggestion for a resolved issue.','已解决的工单不推荐分配。');
      else if(/duplica|重复/i.test(text)&&t.duplicates.length)answer=t.duplicates[0].key+' · '+bi('Compare Q-4821 and C-018 before treating this as a duplicate. No tickets have been merged.','先核对 Q-4821 和 C-018。未合并任何工单。');
      else if(/similar|history|过去|历史|相似/i.test(text)&&t.similar.length)answer=bi('OPS-125 had bundled cost. OPS-104 missed a release. A release manifest distinguishes the two.','OPS-125 的成本已合并，OPS-104 错过发布。核查发布清单可区分两种情况。');
      else if(/evidence|source|原文|来源/i.test(text)){
        const id=text.match(/OPS-\d+/i)?.[0]?.toUpperCase();
        const target=id?data.tickets.find(x=>x.key===id):t;
        answer=target?target.key+' · '+target.evidence.map(e=>'L'+e.line+' '+e.text).join('\n'):bi('No such source in this demo.','演示中没有该来源。');
      }
      else if(/absent from the release|not in the release|未包含在发布/i.test(text))answer=bi('Compare the import timestamp with the release cutoff. See OPS-104.','核对导入时间与发布截止时间，参考 OPS-104。');
      else if(/not bundled|未计入上级/i.test(text))answer=bi('Check the effective date and component mapping for the released configuration.','检查已发布配置中的组件映射与生效日期。');
      else if(/parent (already )?(includes|covers)|is bundled|已计入上级/i.test(text))answer=bi('Reconcile the parent total with the bill of materials. Is the cost included exactly once? See OPS-125.','核对上级部件总额与物料清单。该金额是否已计入一次？参考 OPS-125。');
      else if(/release (log |manifest )?(includes|confirmed)|已确认发布/i.test(text))answer=bi('Check the parent cost against the bill of materials. Is the component bundled? See OPS-125.','核对物料清单，组件成本是否已计入上级部件？参考 OPS-125。');
      else if(/wiki|knowledge|approved|知识库|已审核/i.test(text))answer=localized(t,zh).guidance.map(w=>w.key+' v'+w.version+' · '+w.text).join('\n')||bi('No approved match.','暂无适用的已审核条目。');
      else answer=localized(t,zh)[zh?'steps_zh':'steps'].join('\n');
    } else if(action==='resolve'&&p.key==='OPS-143'&&t.status==='open'){
      delete t.next_question;delete t.worklog;delete t.unassigned;t.status='resolved';t.status_name='Resolved';t.assignee='Mei Lin';t.updated='2026-06-20T12:02:00Z';data.as_of=t.updated;t.handlers=[];t.duplicates=[];t.handler='Mei Lin';
      data.tickets[1].duplicates=[];data.tickets[1].similar.unshift({key:t.key,matched:['Q-4821','C-018'],differences:[]});
      for(const row of data.tickets.slice(0,2)){row.steps.shift();row.steps_zh.shift()}
      const body='Scope: MY ERP quotes\nSymptom: Component cost is blank after import.\nRoot cause: The parent assembly includes the component cost.\nResolution: Keep the parent price and avoid a second charge.\nVerification: Check release inclusion and reconcile the parent assembly total.';
      const facts=body.split('\n');
      evidence(t,'cause',facts[2],'11:44');
      evidence(t,'resolution',facts[3],'11:51');
      evidence(t,'verification','Verification: Confirmed that the parent total includes C-018 exactly once.','12:02');
      t.labels.push({name:'bundled-cost',reason:'parent assembly includes',source:t.key+' L'+t.investigation.cause[0].line});
      data.drafts.unshift({key:t.key,title:t.title,status:'pending',rev:1,base:0,before:'',text:body,issues:[],messages:[],sources:[t.key,'OPS-125','OPS-104']});
      data.drafts[0].revisions=[{rev:1,text:body,method:'drafted',actor:'CaseRelay',at:now}];
      log('drafted','Resolution evidence received.','CaseRelay');
    } else if(!['state','reset'].includes(action)){
      if(!d||p.rev!==d.rev)throw Error('Refresh to see the latest draft.');
      if(['return','approve','reject','apply','reopen'].includes(action)&&!why)throw Error('Enter a decision reason.');
      if(['applied','rejected'].includes(d.status)&&action!=='reopen')throw Error('Open a new revision first.');
      if(action==='feedback'||action==='revise'||action==='edit'){
        if(!text)throw Error('Enter a note first.');
        let next=d.text;
        let reply=bi('OPS-143 confirms release inclusion. OPS-125 shows why a separate price could count the cost twice. Which check should the team add?','OPS-143 已确认发布，OPS-125 说明单独报价可能重复计费。需要增加哪一步核查？');
        if(action==='edit')next=text;
        if(action==='revise'){
          const sub=text.match(/^(?:replace|替换)\s*[:：]\s*(.+?)\s*(?:->|→)\s*(.+)$/i);
          const instruction=text.match(/^((?:add\s+)?instructions?|(?:添加|补充|新增)?操作指引)\s*[:：]\s*(.+)$/i);
          if(instruction){
            const line=(instruction[1].includes('操作指引')?'操作指引：':'Instruction: ')+instruction[2].trim();
            if(next.toLowerCase().includes(line.toLowerCase()))reply=bi('That wording is already present.','已有相同表述。');
            else next+='\n'+line;
          }
          else if(sub&&next.includes(sub[1]))next=next.replace(sub[1],()=>sub[2]);
          else if(/^(add|补充|添加)\s*[:：]/i.test(text))next+='\nVerification: '+text.replace(/^[^:：]+[:：]\s*/,'');
          else if(/bundl|parent|bom|合并|上级|父件/i.test(text))next+='\nVerification: '+bi('Check the BOM for bundled cost before requesting a separate price.','申请单独报价前，核对物料清单中的合并成本。');
          else if(/release|发布/i.test(text))next+='\nVerification: '+bi('Match the import timestamp to the release manifest.','核对导入时间与发布清单。');
          else reply=bi('Try “Add instruction: Verify the release log.” or “Replace: old -> new”.','可输入“操作指引：核对发布日志。”或“替换：旧 -> 新”。');
        }
        if(next!==d.text)reply=bi('Updated the draft. Please check the exact wording before approval.','已修改草稿，请重新审核。');
        d.text=next;
        d.issues=[];if(!/verification|验证/i.test(next))d.issues.push('Add a verification step.');
        if(/always request|一律申请/i.test(next))d.issues.push('Check the bundled cost exception in OPS-125.');
        d.status=d.issues.length?'held':'pending';if(action!=='edit')d.messages.push({role:'senior',text});d.messages.push({role:'agent',text:reply});
      } else if(action==='approve'&&d.status==='pending')d.status='approved';
      else if(action==='reject')d.status='rejected';
      else if(action==='return')d.status='returned';
      else if(action==='reopen'&&['applied','rejected'].includes(d.status)){
        const entry=data.wiki.find(w=>w.key===d.key);
        d.before=entry?.text||'';d.base=entry?.version||0;d.status='returned';
      } else if(action==='apply'&&d.status==='approved'){
        d.status='applied';
        data.wiki=[{key:d.key,title:d.title,text:d.text,version:d.base+1},...data.wiki.filter(w=>w.key!==d.key)];
      } else throw Error('This action needs a new review.');
      d.rev++;log(action,why||'Draft discussion');
      if(oldText!==d.text||action==='apply'||action==='reopen')
        d.revisions.push({rev:d.rev,text:d.text,method:action,actor:data.actor,at:now,version:action==='apply'?d.base+1:undefined});
    }
    const drafts=data.drafts.map(d=>{const preview=translated(d.text,zh);return preview!==d.text?{...d,preview}:d});
    const wiki=data.wiki.map(w=>({...w,title:translated(w.title,zh),text:translated(w.text,zh),original:w}));
    if(action==='ask'){
      const seen=data.tickets.filter(r=>answer.includes(r.key));
      sources=guided(t).guidance.filter(w=>answer.includes(w.key+' v'+w.version)).map(w=>({kind:'wiki',key:w.key,version:w.version}));
      for(const row of seen.length?seen:[t])sources.push({kind:'ticket',key:row.key});
    }
    const selected=drafts.find(d=>d.key===p.replay_key);
    if(action==='state'&&selected){
      const checks=[['OPS-104',/release (?:log|manifest|inclusion)|发布清单/i],['OPS-125',/parent|assembly|bill of materials|上级部件/i],['OPS-115',/refresh|stale|刷新/i]];
      const risks=/always.{0,80}(?:request|charge|price)|一律/iu;
      const counts={gained:0,lost:0,risk:0,unchanged:0,unknown:0};
      const rows=checks.map(([key,re])=>{
       const source=data.tickets.find(t=>t.key===key);
       const status=text=>risks.test(text)?'risk':re.test(text)?'match':'missing';
       const before=status(selected.before),after=status(selected.text);
       const verdict=after==='risk'?'risk':before===after?'unchanged':after==='match'?'gained':'lost';
       counts[verdict]++;
       return {key,cause:source.title,check:source.investigation.verification[0]?.text||'',before,after,verdict};
      });
      replay={key:selected.key,rev:selected.rev,total:3,rows,counts,observed:0};
    }
    return copy({...data,results,replay,tickets:data.tickets.map(r=>localized(r,zh)),drafts,wiki,answer,sources,item_id});
  };
})();
