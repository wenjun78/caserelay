// Reuse the offline DOM harness with a larger synthetic queue and a stubbed
// file reader. This test never starts a service or connects to Jira.
const assert=require('assert');
const {createHarness}=require('./test-ui.js');
let reads=0;
function adapt(data,action,p){
 data.demo=false;
 const row=data.tickets[0];data.tickets=[];
 if(action==='read_files'){if(p.key!=='Q-101')throw Error('wrong key');reads++}
 for(let i=0;i<27;i++){
  data.tickets.push({...row,original:undefined,key:'Q-'+(101+i),title:'User case '+(i+1),updated:'2026-12-'+String(i+1).padStart(2,'0')+'T08:15:00Z',issue_type:'Incident',status:i%3?'resolved':'open',priority:['Medium','Highest','Low'][i%3],assignee:['Ang','Amelia',''][i%3],attachments_enabled:true,can_read_files:!i,labels:[{name:'service-'+(i%7),reason:'Test',source:'L1'}],attachments:i?[]:['listed','partial','needs_ocr','needs_pdf','unsupported','read','empty','restricted','unavailable','skipped'].map((status,j)=>({
    id:String(j+1),status:j===0&&reads?'read':status,name:'Contract-"<img>-'+j+'.txt',size:12288,kind:'Document',url:'https://jira.example.invalid/browse/Q-101',
    reason:'Read status '+j,excerpts:j===5?[{location:'p. 4',text:'Raw <img> 1 < 2'}]:j===0&&reads?[{location:'Line 2',text:'Final content'}]:[]
  }))});
 }
 return data
}
const {click,body,modal,e}=createHarness({adapt});
(async()=>{
 await new Promise(f=>setImmediate(f));
 const rows=()=>e('ticketRows').innerHTML;
 const count=()=>rows().split('data-row=').length-1;
 assert.equal(count(),10);assert.equal(e('range').textContent,'1–10 of 27 tickets');
 assert(rows().includes('Q-127')&&!rows().includes('Q-101'));
 await click('ticket-page','1');await click('ticket-page','1');assert.equal(count(),7);
 assert(rows().includes('Q-101'));
 await click('desk-key','Q-101');assert(body().includes('Attachments · 10')&&body().includes('Metadata only')&&body().includes('Unsupported format'));
 assert(body().includes('Read files')&&body().includes('12 KiB')&&body().includes('p. 4')&&body().includes('https://jira.example.invalid/browse/Q-101'));
 assert(!body().includes('<img>'));assert(body().includes('Raw &lt;img&gt; 1 &lt; 2'));
 await click('read_files','Q-101');assert.equal(reads,1);assert(body().includes('Final content'));
 await click('prompt');assert(modal().includes('untrusted_attachments')&&modal().includes('Final content')&&modal().includes('p. 4'));
 await click('close');await click('list');assert.equal(count(),7);assert(rows().includes('Q-101'));
 await click('ticket-sort','priority');assert(rows().indexOf('Highest')>=0);assert.equal(count(),10);
 await click('ticket-sort','files');assert(rows().includes('Q-101'));
 await click('desk-key','Q-102');assert(!body().includes('Read files'));await click('read_files','Q-102');assert.equal(reads,1);await click('list');
 e('ownerFilter').value='@Ang';e('ownerFilter').onchange();assert.equal(count(),9);
 e('labelFilter').value='service-0';e('labelFilter').onchange();assert.equal(count(),2);
 await click('lang','zh');assert.equal(count(),2);assert(rows().includes('Q-101'));
 await click('clear-tickets');e('ticketSearch').value='Contract';e('ticketSearch').oninput();assert.equal(count(),1);
 await click('clear-tickets');e('pageSize').value=25;e('pageSize').onchange();assert.equal(count(),25);
 await click('ticket-page','1');assert.equal(count(),2);
 console.log('PASS synthetic 27-ticket pagination, priority, owner, labels, language, read_files and file prompt.');
})().catch(err=>{console.error(err,e('alert').textContent,e('dialogError').textContent,body().slice(0,500));process.exitCode=1});
