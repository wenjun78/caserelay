// Run after tools/build_desk.py. The test uses only fictional snapshots.
const assert=require('assert');
const {createHarness}=require('./test-ui.js');
const next=()=>new Promise(resolve=>setImmediate(resolve));
async function summary(adapt){
 const ui=createHarness({adapt});
 await next();
 assert(ui.e('nav').innerHTML.includes('data-act="daily"'));
 await ui.click('daily');
 const area=()=>ui.e('dailyBody');
 const rows=()=>Array.from(area().innerHTML.matchAll(/data-act="desk-key" data-val="([^"]+)"/g),m=>m[1]);
 function choose(day,step){
  area().onclick({target:{closest:()=>({dataset:{day,step}})}});
  return rows();
 }
 function threshold(days){
  const field=ui.e('dailyDays');
  field.value=String(days);
  field.onchange();
  return rows();
 }
 return {ui,area,choose,rows,threshold};
}
(async()=>{
 const {ui,area,choose,rows,threshold}=await summary();
 assert.deepStrictEqual(rows(),['OPS-144','OPS-143']);
 for(const group of ['assigned','quiet','noLog'])assert.deepStrictEqual(choose(group),['OPS-144']);
 assert.deepStrictEqual(threshold(7),[]);
 assert.deepStrictEqual(threshold(3),['OPS-144']);
 for(const group of ['unassigned','created','touched'])assert.deepStrictEqual(choose(group),['OPS-143']);
 assert.deepStrictEqual(choose('unknown'),[]);
 assert.equal(choose('resolved').length,5);
 choose('quiet');
 await ui.click('lang','zh');
 assert(area().innerHTML.includes('无更新'));
 assert.deepStrictEqual(rows(),['OPS-144']);
 await ui.click('desk-key','OPS-144');
 assert(ui.body().includes('OPS-144'));
 await ui.click('daily');
 assert.deepStrictEqual(rows(),['OPS-144']);
 const cases=await summary(data=>{
  data.reviewer=false;
  data.as_of='2026-06-20T11:30:00Z';
  const make=(i,fields)=>({...data.tickets[0],key:'ROW-'+i,title:'Test <img>',status_name:'In progress',
   assignee:'Alex Tan',unassigned:false,created:'2026-06-17T23:59:59Z',updated:'2026-06-18T00:00:01Z',
   worklog:{coverage:'complete',last_day:null},...fields});
  data.tickets=[
   make(1,{status_name:'已分配',worklog:{coverage:'unknown'}}),
   make(2,{status_name:'Reassigned',worklog:{coverage:'complete',last_day:'2026-06-17'}}),
   make(3,{updated:'2026-06-17T23:59:59Z',worklog:{coverage:'complete',last_day:'2026-06-18'}}),
   make(4,{status_name:'Assigned',status:'resolved',updated:'2026-06-17T13:00:00Z'}),
   make(5,{created:'2026-06-19T00:00:00Z',updated:'2026-06-19T01:00:00Z'}),
   make(6,{created:'2026-06-12T07:00:00Z',worklog:undefined,assignee:''}),
   make(7,{worklog:{coverage:'complete',last_day:'2026-06-27'}}),
   make(8,{created:undefined,updated:'invalid'})
  ];
  return data;
 });
 assert.deepStrictEqual(cases.choose('assigned'),['ROW-1']);
 assert.deepStrictEqual(cases.choose('noLog'),['ROW-2']);
 assert.deepStrictEqual(cases.choose('quiet'),['ROW-3']);
 assert.deepStrictEqual(cases.choose('unassigned'),[]);
 assert.deepStrictEqual(cases.choose('unknown').sort(),['ROW-1','ROW-6','ROW-7','ROW-8']);
 assert(!cases.area().innerHTML.includes('<img>'));
 const paged=await summary(data=>{
  data.tickets=Array.from({length:25},(_,i)=>({...data.tickets[0],key:'ROW-'+i,worklog:undefined}));
  return data;
 });
 assert.equal(paged.rows().length,20);
 assert.equal(paged.choose(null,'1').length,5);
 assert.deepStrictEqual(paged.choose('noLog'),[]);
 assert(paged.area().innerHTML.includes('Reading off'));
 assert.equal(paged.choose('unknown').length,20);
 console.log('PASS daily filters, analyst access, dates, unknown coverage, ticket drill-down and paging.');
})().catch(err=>{console.error(err);process.exitCode=1});
