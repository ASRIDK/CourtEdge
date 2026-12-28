'use strict';
// Fixed research alternatives share one accounting engine. Each fixture starts flat.
const paper=require('./simulator.js');
const money=v=>Math.round(v*1e6)/1e6;
const rules=[
  {id:'base',label:'Quote both sides at 2¢ or wider'},
  {id:'flow',label:'Prior minute traded on both sides',flow:true},
  {id:'depth',label:'55 contracts reached each limit in the prior minute',depth:true},
  {id:'stable',label:'Stable midpoint for two minutes',stable:true},
  {id:'wide',label:'Spreads of 4¢ or wider',spread:4},
  {id:'short',label:'Cancel resting quotes after 20 seconds',ttl:20},
  {id:'buffer',label:'Quote 1¢ behind each best bid',offset:1},
  {id:'patient',label:'Quote 2¢ behind each best bid',offset:2},
  {id:'balanced',label:'Two-sided flow and a stable midpoint',flow:true,stable:true},
  {id:'brief',label:'Two-sided flow with a 20-second lifetime',flow:true,ttl:20}
];

function signals(m,rule){
  const prior=new Map(m.windows.map(w=>[w.time,w]));
  return m.windows.concat(m.unresolved).filter(({time,bid,ask})=>{
    const pad=(rule.offset||0)*100;
    if(ask-bid<(rule.spread||2)*100||bid<=pad||ask+pad>=10000)return false;
    const last=prior.get(time-60);
    if(rule.depth){
      if(!last)return false;
      let bids=0,asks=0;
      for(const [,px,qty,side] of last.trades){
        if(side==='no'&&px<=bid)bids+=qty;
        if(side==='yes'&&px>=ask)asks+=qty;
      }
      if(Math.min(bids,asks)<5500)return false;
    }
    if(rule.flow){
      if(!last)return false;
      const volume={yes:0,no:0};
      for(const [,,qty,side] of last.trades)volume[side]+=qty;
      if(Math.min(volume.yes,volume.no)<1000)return false;
    }
    if(rule.stable){
      const earlier=prior.get(time-120);
      if(!last||!earlier)return false;
      const mids=[earlier.bid+earlier.ask,last.bid+last.ask,bid+ask];
      if(Math.max(...mids)-Math.min(...mids)>200)return false;
    }
    return true;
  }).map(w=>w.time).sort((a,b)=>a-b);
}

function replay(m,rule,stress=false,plan=null){
  const opt={...paper.defaults,size:5,delay:stress?2000:1000,slip:stress?2:1,queue:stress?100:50};
  const rows=new Map(m.windows.concat(m.unresolved).map(w=>[w.time,w]));
  const result={orders:0,fills:0,exposed:0,unpriced:0,fees:0,paired:0,inventory:0,
    floor:0,pricedNet:0,net:0,used:0};
  const entries=plan||signals(m,rule).map(t=>[t,rule]);
  for(const [time,action] of entries){
    const w=rows.get(time),pad=(action.offset||0)*100;
    const bid=w.bid-pad,ask=w.ask+pad;
    // Both models reserve the same conservative bound as the paper guard.
    const reserve=money(opt.size*(Math.max(bid,10000-ask)/10000+2*(.004375+.01))+.0001);
    if(money(result.used+reserve)>10)continue;
    result.orders++;
    if(w.reason){
      result.unpriced++;
      result.net=null;
      result.floor=money(result.pricedNet-reserve);
      break;
    }
    const trades=action.ttl?w.trades.filter(x=>x[0]<action.ttl*1e6):w.trades;
    const r=paper.simulate({...w,trades,bid,ask},opt,stress?175:m.makerBps);
    if(!r.fills.length)continue;
    result.fills++;
    if(r.left)result.exposed++;
    result.fees=money(result.fees+r.maker+r.taker);
    result.paired=money(result.paired+r.pairGross);
    result.inventory=money(result.inventory+r.exitGross);
    result.used=money(result.used+Math.max(0,-r.net));
    result.net=result.floor=result.pricedNet=money(result.pricedNet+r.net);
  }
  return result;
}

function diagnose(s){
  const missing=s.unresolved.length;
  const next=s.exposed&&s.exitGross-s.taker<0?
    'Compare unmatched inventory and exit fees against the shorter quote lifetime.':
    missing?'Investigate incomplete quote and trade coverage.':
    s.filled?'Validate against fresh fixtures with higher costs.':'Collect more observations before ranking the rule.';
  return {fullNet:s.baselineNet,pricedNet:s.net,missing,exposed:s.exposed,
    guardEntries:s.guard.entered,guardNet:s.guard.net,next};
}

function evaluate(m,policy={}){
  const {windows,unresolved,...meta}=m;
  const eligible=Object.fromEntries(rules.map(rule=>[rule.id,new Set(signals(m,rule))]));
  const groups=new Map();
  for(const t of eligible.base){
    const k=[eligible.wide.has(t)?'wide':'narrow',eligible.flow.has(t)?'both':'thin',
      eligible.stable.has(t)?'steady':'moving'].join('/');
    if(!groups.has(k))groups.set(k,[]);
    groups.get(k).push(t);
  }
  const pair=(label,orders)=>({label,regular:replay(m,null,false,orders),stress:replay(m,null,true,orders)});
  const contexts={},learned=[];
  for(const [group,times] of groups){
    contexts[group]={};
    for(const rule of rules){
      const orders=times.filter(t=>eligible[rule.id].has(t)).map(t=>[t,rule]);
      contexts[group][rule.id]=pair(rule.label,orders);
      if(policy[group]===rule.id)learned.push(...orders);
    }
  }
  const scores=Object.fromEntries(rules.map(rule=>[rule.id,pair(rule.label,
    Array.from(eligible[rule.id],t=>[t,rule]))]));
  scores.learned=pair('Learn from earlier matches',learned.sort((a,b)=>a[0]-b[0]));
  return {...meta,minutes:windows.length,gaps:unresolved.length,contexts,rules:scores};
}
module.exports={rules,signals,replay,diagnose,evaluate};
if(require.main===module){
  const fs=require('node:fs'),zlib=require('node:zlib');
  const {paths,policy}=JSON.parse(fs.readFileSync(0,'utf8'));
  process.stdout.write(JSON.stringify(paths.map(path=>evaluate(JSON.parse(zlib.gunzipSync(fs.readFileSync(path))),policy))));
}
