'use strict';
// One independent opportunity per minute. Previous quote is known before entry.
const paper=require('./simulator.js');
// Historical comparison only. Leave five seconds for prints to arrive.
function earlierFlow(prev,w){
  if(!prev||prev.reason)return null;
  let bids=0,asks=0,total=0;
  for(const [us,px,qty,side] of prev.trades){
    if(us<0||us>=55000000)continue;
    total+=qty;
    if(side==='no'&&px<=w.bid)bids+=qty;
    if(side==='yes'&&px>=w.ask)asks+=qty;
  }
  return [bids/100,asks/100,total/100];
}
function label(w,maker,stress){
  if(w.reason)return null;
  const opt={...paper.defaults,size:5,delay:stress?2000:1000,slip:stress?2:1,queue:stress?100:50};
  const r=paper.simulate(w,opt,stress?175:maker);
  return {kind:!r.fills.length?'none':r.left?'exposed':'paired',net:r.net};
}
function rows(m){
  const quotes=new Map([...m.windows,...m.unresolved].map(x=>[x.time,x]));
  const result=[];
  for(const time of [...quotes.keys()].sort((a,b)=>a-b)){
    const w=quotes.get(time),prev=quotes.get(time-60);
    if(w.ask-w.bid<200)continue;
    result.push({event:m.event,time,bid:w.bid,ask:w.ask,prior:prev?[prev.bid,prev.ask]:null,
      flow:earlierFlow(prev,w),regular:label(w,m.makerBps,false),stress:label(w,m.makerBps,true)});
  }
  return result;
}
module.exports=rows;
if(require.main===module){
  const fs=require('node:fs'),z=require('node:zlib');
  const paths=JSON.parse(fs.readFileSync(0,'utf8'));
  process.stdout.write(JSON.stringify(paths.flatMap(p=>rows(JSON.parse(z.gunzipSync(fs.readFileSync(p)))))));
}
