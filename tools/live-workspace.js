const path=require('path'),url=new URL(require('fs').readFileSync(0,'utf8'));
(async()=>{
 const local=await fetch(url.origin+'/'), page=await local.text();
 const senior=process.argv[2]==='senior';
 const assert=require('assert');
 const {createHarness}=require('./test-ui.js');
 class MapWrapper extends Map{setItem(k,v){this.set(k,v)}getItem(k){return this.get(k)}}
 const browser={location:url,history:{replaceState:()=>{}},sessionStorage:new MapWrapper,fetch:(route,o)=>fetch(url.origin+route,{...o,headers:{...o.headers,Origin:url.origin}})};
 const {click,e,body,modal,decide,submit}=createHarness({page,browser});
 await (async()=>{
  for(let i=0;i<300&&!e('ticketRows')?.innerHTML.includes('OPS-143');i++)await new Promise(f=>setTimeout(f,20));
  assert(body().includes('Ticket queue')&&e('ticketRows').innerHTML.includes('OPS-125'));
  if(process.argv[2]==='model'){
   await click('reports');
   e('reportKey').value='OPS-143';e('reportKey').onchange();
   e('reportText').value='Include a release check.';e('reportText').oninput();
   await submit('submitReport');
   await click('review-items');
   assert(body().includes('Local LLM suggestion'));
   await click('preview-item','1');
   assert(modal().includes('Verify the release date.')&&modal().includes('Save as draft'));
   await click('save-preview');
   assert(body().includes('Verify the release date.')&&body().includes('Model suggestion'));
   e('remarks').value='Check the original date.';
   await click('preview-model');
   assert(modal().includes('Check the original date.'));
   await click('close');assert(!body().includes('Instruction: Check the original date.'));
   await decide('approve');await decide('apply');
   await click('ask-wiki');await click('ask','Which component cost check from OPS-143?');
   assert(body().includes('Wiki · OPS-143 v1')&&body().includes('Local LLM'));
   await click('cited-page','OPS-143');assert(modal().includes('Verify the release date.'));
   console.log('PASS served UI · feedback, model preview, cancellation, review, applied citation');
   return;
  }
  await click('filter-status','open');assert(!e('ticketRows').innerHTML.includes('OPS-125'));
  await click('desk-key','OPS-143');assert(body().includes('Back to list'));
  await click('list');assert(!e('ticketRows').innerHTML.includes('OPS-125'));await click('clear-tickets');
  await click('desk-key','OPS-143');
  assert(body().includes('release-note.eml')&&body().includes('component-costs.csv')&&body().includes('124.00 MYR'));
  await click('ask','Read the attached files');assert(body().includes('release-note.eml'));
  await click('prompt');assert(modal().includes('untrusted_attachments')&&modal().includes('124.00 MYR'));await click('close');
  assert(body().includes('OPS-143')&&body().includes('quote-support')&&body().includes('Investigation record'),body().slice(0,500));
  assert.equal(e('nav').innerHTML.includes('Daily log'),senior);
  await click('ask','Who is the pricer?');assert(body().includes('Yuna Lim'));
  await click('ask','Show comments for OPS-125');assert(body().includes('Kept the bundled amount'));
  await click('pricers');assert(e('profiles').innerHTML.includes('Yuna Lim')&&e('profiles').innerHTML.includes('Anika Rao'));
  e('market').value='MY';e('market').onchange();assert(!e('profiles').innerHTML.includes('Anika Rao'));
  await click('source','OPS-125','7');assert(modal().includes('MY ERP pricer: Yuna Lim')&&e('sourceLine'));await click('close');
  await click('lang','zh');assert.equal(e('market').value,'MY');
  await click('desk-key','OPS-125');assert(body().includes('报价单缺少组件成本'));
  await click('source','OPS-125');assert(modal().includes('MY ERP component cost missing on a quote'));await click('close');
  await click('lang','en');assert(body().includes('Resolution: Kept the bundled amount'));
  await click('desk-key','OPS-143');await click('lang','zh');await click('ask','定价人是谁？');assert(body().includes('请核实当前职责'));
  if(senior){
   await click('resolve','OPS-143');assert(body().includes('审核反馈'));
   await click('file-evidence','OPS-143');assert(modal().includes('release-note.eml')&&modal().includes('component-costs.csv'));await click('close');
   e('remarks').value='操作指引：检查币种。';await click('revise');assert(body().includes('检查币种'));
   await click('lang','en');assert(body().includes('Reviewer feedback'));
   await decide('approve');assert(body().includes('Approved · not applied'));await decide('apply');assert(body().includes('Applied'));
  }
  await click('desk-key','OPS-144');assert(body().includes('检查币种'));
  console.log('PASS live served UI ·',senior?'senior':'analyst');
 })().catch(err=>{console.error(err,e('alert').textContent,e('dialogError').textContent,body().slice(0,500));process.exitCode=1});
})()
