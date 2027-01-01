// Run with Node.js against the generated fictional demo. The minimal DOM
// exercises event handlers and rendered content, without measuring layout.
const fs=require('fs'), vm=require('vm'),assert=require('assert');
const demoFile=__dirname+'/../references/desk-demo.html';
function createHarness({page,adapt,browser={}}={}){
const html=page??fs.readFileSync(demoFile,'utf8');
const store={},events={};
class El{
 constructor(id){this.id=id;this.value='';this.scrollHeight=0;this.open=false;this.style={};this.classList={add:()=>{}};this.dataset={};this.nodes=[]}
 set innerHTML(v){
  this.html=v;
  for(const child of this.nodes)delete store[child];
  this.nodes=[];
  for(const m of v.matchAll(/<(\w+)[^>]*\bid="([a-zA-Z]+)"[^>]*>/g)){
   let [,tag,id]=m;
   if(!store[id])store[id]=new El(id);
   this.nodes.push(id);
   if(tag==='textarea'){
    store[id].value=v.slice(m.index+m[0].length).split('</textarea>')[0].replaceAll('&gt;','>').replaceAll('&lt;','<').replaceAll('&amp;','&');
   }
  }
 }
 get innerHTML(){return this.html||''}
 querySelector(){return this.area??=new El('textarea')}
 focus(){}
 setAttribute(){}
 removeAttribute(){}
 showModal(){this.open=true}
 close(){this.open=false}
 scrollIntoView(){}
}
const e=id=>store[id];
const document={getElementById:e,body:new El('body'),documentElement:new El('html'),querySelectorAll:s=>[],addEventListener:(name,cb)=>{events[name]=cb}};
for(const id of ['main','top','nav','foot','updates','dialog','dialogTitle','dialogError','dialogContent','close','alert'])store[id]=new El(id);
const context={document,window:{scrollTo:()=>{},setInterval:()=>1},URL,console,setTimeout:()=>1,clearTimeout:()=>{},...browser};
vm.createContext(context);
const parts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]);
assert.equal(parts.length,2,'Expected an adapter and a workspace script.');
vm.runInContext(parts[0],context);
const relay=vm.runInContext('relay',context);
if(adapt){
 context.simulated=async(action,payload)=>adapt(await relay('state',payload),action,payload);
 vm.runInContext('(function(relay){'+parts[1]+'})(simulated)',context);
}else vm.runInContext(parts[1],context);
async function click(a,v='',line){
 const b={dataset:{act:a,val:v,line}};
 await events.click({target:{closest:()=>b}});
 await new Promise(f=>setImmediate(f));
}
const body=()=>e('main').innerHTML+(e('revisionResult')?.innerHTML||''),modal=()=>e('dialogContent').innerHTML;
async function decide(a){
 await click(a);
 assert(e('dialog').open&&e('why'));
 await click('confirm',a);
 assert(e('dialog').open);
 e('why').value='Checked fictional examples.';
 await click('confirm',a);
 assert(!e('dialog').open);
}
async function submit(id){
 await events.submit({target:e(id),preventDefault:()=>{}});
 await new Promise(f=>setImmediate(f));
}
return {click,decide,body,modal,e,relay,submit};
}
module.exports={createHarness};

if(require.main===module){
const {click,decide,body,modal,e,relay}=createHarness();
(async()=>{
 await new Promise(f=>setImmediate(f));
 const rows=()=>e('ticketRows').innerHTML;
 assert(body().includes('Ticket queue')&&rows().includes('OPS-143')&&rows().includes('OPS-115'));
 assert.equal((rows().match(/data-act="ticket-sort"/g)||[]).length,7);
 await click('filter-status','open');assert(rows().includes('OPS-143')&&!rows().includes('OPS-115'));
 await click('filter-status','resolved');assert(!rows().includes('OPS-143')&&rows().includes('OPS-115'));
 await click('clear-tickets');await click('ticket-sort','key');assert(rows().indexOf('OPS-104')<rows().indexOf('OPS-143'));
 await click('ticket-sort','key');assert(rows().indexOf('OPS-104')>rows().indexOf('OPS-143'));
 e('ticketSearch').value='OPS-143';e('ticketSearch').oninput();assert(rows().includes('OPS-143')&&!rows().includes('OPS-144'));
 await click('desk-key','OPS-143');assert(body().includes('Back to list'));
 await click('list');assert.equal(e('ticketSearch').value,'OPS-143');assert(!rows().includes('OPS-144'));
 e('ticketSearch').value='empty-search-123';e('ticketSearch').oninput();assert(rows().includes('No tickets match'));
 const fixture=await relay('state',{lang:'en'});
 const withFiles=fixture.tickets.filter(x=>x.attachments?.length);
 assert(withFiles.some(r=>r.key==='OPS-143'));
 await click('clear-tickets');
 e('ownerFilter').value='@Mei Lin';e('ownerFilter').onchange();
 assert(rows().includes('OPS-125')&&!rows().includes('OPS-144'));
 e('labelFilter').value='bundled-cost';e('labelFilter').onchange();
 assert(rows().includes('OPS-125')&&!rows().includes('OPS-115'));
 for(const r of withFiles){
  await click('clear-tickets');
  const file=r.attachments[0];
  e('ticketSearch').value=file.name;e('ticketSearch').oninput();assert(rows().includes(r.key));
  await click('desk-key',r.key);assert(body().includes('Attachments')&&!body().includes('Read files'));
  if(r.key==='OPS-143'){
   for(const s of ['quote-screen.png','OCR 1','release-note.eml','Body 1','component-costs.xlsx','Costs!A2'])assert(body().includes(s));
   await click('ask','What is in component-costs.xlsx?');assert(body().includes('Costs!B2 · Included in parent'));
  }
  if(r.key==='OPS-109')assert(body().includes('Unsupported format'));
  if(file.excerpts?.length){
   assert(body().includes('File evidence'));await click('prompt');
   assert(modal().includes('untrusted_attachments')&&modal().includes('location'));
   await click('close');
  }
  await click('list');assert.equal(e('ticketSearch').value,file.name);
 }
 if(withFiles.length)console.log('Verified demo file panels on',withFiles.map(x=>x.key));
 await click('clear-tickets');await click('desk-key','OPS-143');
 assert(body().includes('OPS-143')&&body().includes('Mei Lin')&&body().includes('OPS-125')&&body().includes('OPS-144'));
 await click('source','OPS-125');assert(modal().includes('Root cause'));
 await click('close');
 await click('person','0');assert(modal().includes('OPS-119'));
 await click('close');
 await click('ask','Who handled this?');assert(body().includes('Mei Lin handled'));
 await click('ask','<script>badtext</script>');assert(!body().includes('<script>')&&body().includes('badtext'));
 await click('prompt','OPS-143');assert(modal().includes('OPS-144')&&modal().includes('investigation')&&modal().includes('local_label_suggestions'));
 await click('close');assert(body().includes('missing-cost')&&body().includes('quote-support'));
 await click('label-info','0');assert(modal().includes('Component cost'));await click('close');
 await click('ask','Who is the pricer?');assert(body().includes('Yuna Lim'));
 await click('ask','Show comments for OPS-125');assert(body().includes('Kept the bundled amount'));
 e('comments').open=true;
 e('question').querySelector().value='Pending question';e('question').querySelector().oninput();
 await click('lang','en');assert(e('top').innerHTML.includes('lang="en" aria-pressed="true"'));
 await click('lang','zh');await click('lang','zh');assert(body().includes('排查')&&body().includes('导入后组件成本缺失'));
 assert(e('comments').open);assert.equal(e('question').querySelector().value,'Pending question');
 assert(e('top').innerHTML.includes('lang="zh" aria-pressed="true"'));
 await click('source','OPS-143','2');assert(modal().includes('Component cost missing after import')&&e('sourceLine'));await click('close');
 await click('ask','定价人是谁？');assert(body().includes('请核实当前职责'));
 await click('ask','OPS-125 的解决方案');assert(body().includes('工单记录'));
 await click('pricers');assert(e('profiles').innerHTML.includes('Yuna Lim')&&e('profiles').innerHTML.includes('前任定价人'));
 e('system').value='ERP';e('system').onchange();e('market').value='MY';e('market').onchange();
 assert(!e('profiles').innerHTML.includes('Anika Rao'));
 await click('lang','en');assert.equal(e('system').value,'ERP');assert.equal(e('market').value,'MY');
 assert(e('profiles').innerHTML.includes('Yuna Lim')&&!e('profiles').innerHTML.includes('Anika Rao'));
 e('pricerSearch').value='Yuna';e('pricerSearch').oninput();assert(!e('profiles').innerHTML.includes('Jules Tan')&&e('profiles').innerHTML.includes('OPS-125'));
 await click('source','OPS-125','5');assert(modal().includes('MY ERP pricer: Yuna Lim')&&e('sourceLine'));await click('close');
 await click('clear-pricers');assert(e('profiles').innerHTML.includes('Anika Rao'));
 await click('desk-key','OPS-144');assert(body().includes('Blank component cost on quote Q-4821'));
 await click('source','OPS-144');assert(modal().includes('报价单 Q-4821 的组件成本为空'));await click('close');
 await click('desk-key','OPS-125');assert(body().includes('Resolution: Kept the bundled amount')&&body().includes('Verification:'));
 await click('lang','zh');assert(body().includes('上级部件成本已包含该组件的成本'));
 await click('lang','en');
 await click('pick','ticket');assert(e('results').innerHTML.includes('OPS-115'));
 await click('desk-key','OPS-115');assert(body().includes('stale quote'));
 await click('desk-key','OPS-143');
 await click('resolve','OPS-143');assert(body().includes('Reviewer feedback'));
 if(withFiles.some(r=>r.key==='OPS-143')){
  assert(body().includes('data-act="file-evidence"'));
  await click('file-evidence','OPS-143');
  assert(modal().includes('Attachments')&&modal().includes('File evidence')&&!modal().includes('Read files'));
  await click('close');assert(body().includes('Reviewer feedback'));
 }
 e('remarks').value='Pending feedback';e('remarks').oninput();
 await click('lang','zh');assert(body().includes('翻译预览'));assert.equal(e('remarks').value,'Pending feedback');
 await click('approve');assert(modal().includes('Resolution:')&&!modal().includes('翻译预览'));await click('close');
 await click('lang','en');
 e('remarks').value='Source?';await click('feedback');assert(body().includes('Which check'));
 e('remarks').value='Add a check for bundled cost';await click('revise');assert(body().includes('BOM'));
 e('remarks').value='Add instruction: Confirm the amount.';await click('revise');
 e('remarks').value='操作指引：检查币种。';await click('revise');
 await click('edit');assert(e('manual').value.includes('BOM'));
 e('manual').value+='\nVerification: another test';await click('save-edit');assert(body().includes('another test'));
 await decide('return');assert(body().includes('Changes requested'));
 e('remarks').value='Add: Check date.';await click('revise');
 await decide('approve');assert(body().includes('Approved · not applied'));
 e('remarks').value='Can you double check?';await click('feedback');assert(body().includes('Awaiting review'));
 await decide('approve');
 await click('wiki');assert(!e('articles').innerHTML.includes('another test'));
 await click('review');await decide('apply');assert(body().includes('Applied'));
 await click('wiki-key','OPS-143');assert(e('articles').innerHTML.includes('another test'));
 await click('desk-key','OPS-144');assert(body().includes('another test'));
 await click('refresh');await click('refresh');
 assert(body().includes('OPS-143 v1 — Instruction: Confirm the amount.')&&body().includes('OPS-143 v1 — Verification: another test'));
 await click('lang','zh');assert(body().includes('OPS-143 v1 — 操作指引：检查币种。'));await click('lang','en');
 await click('review');await decide('reopen');await decide('reject');assert(body().includes('Rejected'));
 await click('log');assert(body().includes('Checked fictional examples.'));
 await click('reset');await click('confirm-reset');assert(body().includes('Ticket queue'));
 await click('desk-key','OPS-143');assert(body().includes('Simulate resolution'));
 console.log('PASS DOM logic. No layout check.');
})().catch(err=>{console.log(e('alert').textContent,e('dialogError').textContent,body().slice(0,220));console.error(err);process.exitCode=1})
}
