const test=require('node:test');
const assert=require('node:assert/strict');
const paper=require('../simulator.js');
const opt={size:10,queue:5,delay:1000,slip:1,spread:2,strict:false};
const windowAt=(trades=[],details={})=>({ticker:'T',time:60,bid:4700,ask:5100,
  closeBid:4400,closeAsk:4600,trades,...details});
const trade=(seconds,p,q,side='no',id='a')=>[seconds*1e6,p,q*100,side,id];
function replay(trades,options={},details={}){
  return paper.simulate(windowAt(trades,details),{...opt,...options});
}

test('a narrowing quote without opposing trades creates no fills or fees',()=>{
  const r=replay([trade(4,4700,20,'yes'),trade(7,5100,10,'no','b')]);
  assert.deepEqual([r.yes,r.no,r.net,r.maker,r.taker],[0,0,0,0,0]);
});
test('queue is per side, fractional volume is conserved and orders are capped',()=>{
  const r=replay([trade(.5,4700,40),trade(2,4700,4,'no','b'),trade(4,4700,3.25,'no','c'),
                  trade(7,5100,30,'yes','d'),trade(8,5100,45,'yes','e')]);
  assert.deepEqual([r.yes,r.no,r.paired,r.left],[2.25,10,2.25,7.75]);
  assert.deepEqual(r.fills.map(f=>f.id),['c','d']);
  assert.equal(r.closePrice,5300);
  assert.equal(r.inventory,'NO');
  assert.equal(r.pairGross,.09);
  assert.equal(r.exitGross,.31);
});
test('one-sided adverse movement loses value and incurs exit fees',()=>{
  const r=replay([trade(1,4700,15)]);
  assert.equal(r.closePrice,4300);
  assert.equal(r.inventory,'YES');
  assert.equal(r.exitGross,-.4);
  assert.equal(r.maker,.0436);
  assert.equal(r.taker,.1716);
  assert.equal(r.net,-.6152);
});
test('matched inventory receives the spread and pays two maker fees only',()=>{
  const r=replay([trade(2,4700,15),trade(4,5100,15,'yes','b')]);
  assert.deepEqual([r.pairGross,r.exitGross,r.maker,r.taker,r.net],[.4,0,.0874,0,.3126]);
});
test('direct-member rounding credit carries across fills of the same order only',()=>{
  const tiny=replay([trade(1,4700,.01),trade(2,5100,.01,'yes','b'),trade(3,4700,.01,'no','c')],{queue:0});
  assert.deepEqual(tiny.fills.map(f=>f.fee),[.0001,.0001,0]);
  assert.equal(tiny.maker,.0002);
  const fractional=replay([trade(1,4701,.01)],{queue:0},{bid:4701,closeBid:4401});
  assert.equal(fractional.maker,.000099);
  assert.equal(fractional.taker,.000201);
  assert.equal(fractional.net,-.0007);
});
test('through trades bypass the queue, strict mode ignores a touch and caps at print size',()=>{
  const r=replay([trade(2,4700,200),trade(3,4600,1,'no','b'),trade(60,5100,100,'yes','c')],{strict:true});
  assert.equal(r.yes,1);
  assert.equal(r.no,0);
  assert.equal(r.fills[0].price,4700);
});
test('an adverse trade through a quote in transit cancels the entry',()=>{
  const r=replay([trade(.1,4600,2),trade(4,5100,15,'yes','b')]);
  assert.equal(r.stale,true);
  assert.equal(r.net,0);
  assert.equal(r.fills.length,0);
});
test('bookkeeping aggregates across time and filters using only the entry spread',()=>{
  const data={windows:[windowAt([trade(2,4700,15)]),
    windowAt([trade(2,4700,15),trade(4,5100,15,'yes','b')],{time:120}),
    windowAt([],{time:180,ask:4800}),windowAt([],{time:240})]};
  const result=paper.run(data,opt);
  assert.deepEqual([result.rows.length,result.filled,result.exposed,result.balanced],[3,2,1,1]);
  assert.equal(result.net,-.3026);
  assert.equal(result.drawdown,.6152);
  assert.equal(result.rows.at(-1).cumulative,-.3026);
  assert.throws(()=>paper.run(data,{...opt,delay:-1}),/Invalid/);
});

test('one-minute extension uses the next bid, deducts fees and never adds size',()=>{
  const first=windowAt([trade(2,4700,15)]);
  const next=windowAt([],{time:120,bid:4400,ask:4600,closeBid:5200,closeAsk:5500});
  const study=paper.run({windows:[first,next]},opt);
  assert.ok(study.guard);
  const r=study.rows[0];
  assert.equal(r.later,.1814);
  assert.equal(study.guard.recovery.recovered,1);
  assert.equal(study.guard.recovery.observed,1);
  assert.equal(study.guard.recovery.exit,-.6152);
  assert.equal(study.guard.recovery.wait,.1814);
  assert.equal(study.guard.entered,0);
  assert.equal(study.guard.net,0);
  assert.equal(study.guard.held,0);
  assert.equal(study.guard.matched,0);
});
test('unavailable follow-up and a different ticker cannot count as a recovery',()=>{
  const result=paper.run({windows:[windowAt([trade(3,5100,15,'yes')],{closeBid:5600,closeAsk:6000}),
    windowAt([],{time:120,ticker:'U'}),windowAt([],{time:180})]},opt);
  assert.ok(result.guard);
  assert.equal(result.guard.recovery.missing,1);
  assert.equal(result.guard.recovery.observed,0);
  assert.equal(result.rows[0].later,null);
});

function practice(motion='quiet',loser=false){
  const windows=[];
  for(let i=0;i<25;i++){
    const time=60+i*180;
    const ticker='T'+Math.floor(i/6);
    const video={state:motion,frameMs:time*1000-300,availableMs:time*1000-100};
    const trades=loser||i===24?[trade(2,4700,15)]:[trade(2,4700,15),trade(4,5100,15,'yes','b')];
    windows.push(windowAt(trades,{ticker,time,motion:video,
      exitMotion:{state:'quiet',frameMs:time*1000+59000,availableMs:time*1000+59500}}));
    windows.push(windowAt([],{ticker,time:time+60,bid:4400,ask:4500,closeBid:5200,closeAsk:5500,
      motion:{state:'quiet',frameMs:time*1000+59000,availableMs:time*1000+59500}}));
  }
  return windows;
}

test('an entry requires past evidence, fresh aligned video and affordable worst-case exposure',()=>{
  const d=practice(),run=windows=>paper.run({windows},opt);
  const result=run(d);
  assert.ok(result.guard);
  assert.equal(result.guard.entered,1);
  assert.equal(result.rows.at(-1).decision,'Enter');
  assert.equal(result.guard.net,-.6152);
  assert.equal(result.guard.held,0);
  assert.equal(run(practice('active')).guard.entered,0);
  assert.equal(run(d.map(w=>({...w,ticker:'one'}))).guard.entered,0);
  for(const ms of [1,-3000]){
    const delayed=practice();
    delayed.at(-2).motion={state:'quiet',frameMs:delayed.at(-2).time*1000+ms,availableMs:delayed.at(-2).time*1000+ms};
    assert.equal(run(delayed).guard.entered,0);
  }
  assert.equal(paper.run({windows:d},{...opt,budget:2}).guard.entered,0);
  assert.throws(()=>paper.run({windows:d},{...opt,budget:-1}),/Invalid/);
});
test('wait only with prior break-even evidence and terminate after one extension',()=>{
  const windows=practice('quiet',true);
  const r=paper.run({windows},opt);
  assert.ok(r.guard);
  assert.equal(r.guard.entered,1);
  assert.equal(r.guard.held,1);
  assert.equal(r.guard.net,.1814);
  const active=practice('quiet',true);
  active.at(-2).exitMotion.state='active';
  assert.equal(paper.run({windows:active},opt).guard.held,0);
  windows.at(-1).closeBid=1200;
  const bad=paper.run({windows},opt);
  assert.equal(bad.guard.held,1);
  assert.ok(bad.guard.net<0);
  assert.equal(bad.rows.at(-1).decision,r.rows.at(-1).decision);
  windows.pop();
  const missing=paper.run({windows},opt);
  assert.equal(missing.guard.unpriced,1);
  assert.equal(missing.guard.net,null);
});
test('a later good exit cannot change the prior entry or extend a losing strategy without evidence',()=>{
  const windows=practice('quiet',true);
  for(const w of windows)if(w.bid===4400)w.closeBid=4000;
  const result=paper.run({windows},opt);
  assert.ok(result.guard);
  assert.equal(result.guard.entered,0);
  assert.equal(result.guard.marketOnly.entered,0);
  assert.equal(result.guard.recovery.recovered,0);
});

test('simultaneous orders are limited and losses cannot replenish the budget',()=>{
  const windows=practice();
  const entry=windows.at(-2);
  windows.push({...entry,ticker:'U'});
  const time=entry.time+180;
  windows.push({...entry,time,ticker:'V',bid:5300,ask:5700,motion:{state:'quiet',availableMs:time*1000,frameMs:time*1000}});
  const result=paper.run({windows},{...opt,budget:6});
  assert.equal(result.guard.entered,1);
  assert.equal(result.rows.at(-2).decision,'Position pending');
  assert.equal(result.rows.at(-1).decision,'Loss limit');
  assert.equal(result.guard.lossUsed,.6152);
  assert.equal(result.rows.at(-1).marketDecision,'Loss limit');
});

test('filtering by match preserves previous evidence, other positions and portfolio budget',()=>{
  const windows=practice();
  windows.push({...windows.at(-2),ticker:'U'});
  const full=paper.run({windows},opt);
  const selected=paper.run({windows},{...opt,ticker:'T4'});
  assert.equal(selected.rows[0].decision,'Enter');
  assert.equal(selected.rows[0].priorFills,24);
  assert.equal(selected.rows[0].marketDecision,'Enter');
  assert.equal(selected.guard.net,full.guard.net);
  const blocked=paper.run({windows},{...opt,ticker:'U'});
  assert.equal(blocked.rows[0].decision,'Position pending');
  assert.equal(blocked.guard.entered,0);
  assert.equal(blocked.guard.lossUsed,full.guard.lossUsed);
});

test('a later data gap never removes a candidate or frees an unpriced position',()=>{
  const windows=practice();
  const w=windows.at(-2);
  const missing={ticker:w.ticker,time:w.time,bid:w.bid,ask:w.ask,motion:w.motion,reason:'Missing exit quote'};
  windows.splice(-2);
  const time=w.time+180;
  windows.push({...w,time,ticker:'Z',motion:{state:'quiet',availableMs:time*1000,frameMs:time*1000}});
  const result=paper.run({windows,unresolved:[missing]},opt);
  assert.equal(result.candidates,26);
  assert.equal(result.windows,25);
  assert.equal(result.baselineNet,null);
  assert.equal(result.unresolved[0].decision,'Enter');
  assert.equal(result.unresolved[0].marketDecision,'Enter');
  assert.equal(result.unresolved[0].net,null);
  assert.equal(result.guard.entered,1);
  assert.equal(result.guard.unpriced,1);
  assert.equal(result.guard.net,null);
  assert.equal(result.guard.marketOnly.net,null);
  assert.equal(result.rows.at(-1).decision,'Position pending');
  const gapsOnly=paper.run({windows:[],unresolved:[missing]},opt);
  assert.equal(gapsOnly.windows,0);
  assert.equal(gapsOnly.candidates,1);
  assert.equal(gapsOnly.baselineNet,null);
});

test('a prior missing outcome cannot make a profitable history look complete',()=>{
  const windows=practice();
  const missing={...windows[0],time:0,ticker:'X',reason:'Missing trade coverage',
    motion:{state:'quiet',frameMs:0,availableMs:0}};
  const r=paper.run({windows,unresolved:[missing]},opt);
  assert.equal(r.rows.at(-1).decision,'Incomplete history');
  assert.equal(r.guard.marketOnly.entered,0);
});

test('five-second price changes respect side, size, stale trades and exact time boundaries',()=>{
  const trades=[trade(1,4700,15),trade(6,4500,1,'no','b'),trade(6.01,4600,1,'no','c'),
    trade(9,5100,10,'yes','d'),trade(12,5000,10,'yes','e')];
  const r=paper.run({windows:[windowAt(trades)]},opt);
  assert.equal(r.baselineNet,r.net);
  assert.deepEqual(r.rows[0].fills.map(f=>f.move5s),[-2,1]);
  assert.equal(r.movement.meanCents,-1);
  assert.equal(r.movement.adverseQty,10);
  assert.equal(r.movement.observedQty,15);
  assert.equal(r.movement.totalQty,15);
  const late=windowAt([trade(58,4700,15),trade(59,4700,1)]);
  const next=windowAt([trade(3,4900,5)],{time:120,bid:4800,ask:4900});
  for(const extra of [[],[{...next,ticker:'X'}],[{...next,time:180}]]){
    const gap=paper.run({windows:[late,...extra]},opt);
    assert.equal(gap.rows[0].fills[0].move5s,null);
    assert.equal(gap.movement.meanCents,null);
  }
  const follow=paper.run({windows:[late,next]},opt);
  assert.equal(follow.rows[0].fills[0].move5s,2);
  assert.equal(follow.rows[0].decision,paper.run({windows:[late]},opt).rows[0].decision);
});
