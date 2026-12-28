const test=require('node:test');
const assert=require('node:assert/strict');
const lab=require('../lab.cjs');
const paper=require('../simulator.js');
const trade=(t,side,price)=>[t*1000000,price,15000,side,t+'-'+side];
function row(time,extra={}){
  return {time,ticker:'m',bid:4700,ask:5100,closeBid:4600,closeAsk:5200,
    trades:[trade(4,'no',4700),trade(7,'yes',5100)],...extra};
}
const match=windows=>({event:'ev',ticker:'m',makerBps:0,windows,unresolved:[]});

test('paired liquidity needs prior size at both current limits, even when the new tape looks ideal',()=>{
  const rule=lab.rules.find(x=>x.id==='depth');
  assert.ok(rule);
  const small=row(0,{trades:[trade(1,'yes',5100),[2e6,4700,5499,'no','a']]});
  const inside=row(0,{trades:[trade(1,'yes',5050),trade(2,'no',4700)]});
  for(const past of [small,inside])assert.deepEqual(lab.signals(match([past,row(60)]),rule),[]);
  assert.deepEqual(lab.signals(match([row(0),row(60,{trades:[]})]),rule),[60]);
});

test('new fee schedule is explicit and never changes the default ATP replay',()=>{
  assert.equal(paper.simulate(row(0),paper.defaults,0).maker,0);
  assert.equal(paper.simulate(row(0),paper.defaults).maker,.0874);
});
test('decisions see current bid and ask, and completed earlier minutes only',()=>{
  const past=row(0);
  for(const rule of lab.rules){
    const yes=lab.signals(match([past,row(60)]),rule);
    const no=lab.signals(match([past,row(60,{trades:[],closeBid:10})]),rule);
    assert.deepEqual(yes,no);
  }
  const rule=lab.rules.find(r=>r.id==='flow');
  assert.deepEqual(lab.signals(match([past,row(60),row(180)]),rule),[60]);
  assert.deepEqual(lab.signals(match([row(0,{trades:[trade(1,'no',4400)]}),row(60)]),rule),[]);
});
test('unpriced entries lock further simulated orders and charge the full reserve',()=>{
  const m=match([row(0),row(120)]);
  m.unresolved=[{time:60,ticker:'m',bid:4700,ask:5100,reason:'Missing exit quote'}];
  const a=lab.replay(m,lab.rules[0]);
  assert.equal(a.orders,2);
  assert.equal(a.unpriced,1);
  assert.equal(a.fills,1);
  assert.equal(a.net,null);
  assert.ok(a.floor<0);
  assert.ok(a.floor>=-10);
});
test('stress keeps the rule fixed and increases fees and queue pressure',()=>{
  const m=match([row(0),row(60)]);
  const first=lab.replay(m,lab.rules[0]);
  const stress=lab.replay(m,lab.rules[0],true);
  assert.equal(first.fills,2);
  assert.equal(first.net,.4);
  assert.ok(stress.net<first.net);
  assert.ok(stress.fees>0);
});
test('a learned policy is frozen by context and never fills in an unseen context',()=>{
  const m=match([row(0),row(60),row(120),row(180)]);
  const result=lab.evaluate(m,{});
  assert.equal(result.rules.learned.regular.orders,0);
  const keys=Object.keys(result.contexts);
  assert.ok(keys.length>1);
  const key=keys.at(-1);
  const learned=lab.evaluate(m,{[key]:'base'});
  const cohort=result.contexts[key].base;
  assert.equal(learned.rules.learned.regular.orders,cohort.regular.orders);
  assert.equal(learned.rules.learned.stress.floor,cohort.stress.floor);
  assert.ok(learned.rules.learned.regular.orders<4);
});
test('loss budget bounds orders, including more than one liquidation',()=>{
  const m=match(Array.from({length:50},(_,i)=>row(60*i,{trades:[trade(4,'no',4700)],closeBid:0})));
  const r=lab.replay(m,lab.rules[0]);
  assert.ok(r.floor>=-10);
  assert.ok(r.orders<=4);
});
test('a later bid cannot earn money if the second leg misses the quote lifetime',()=>{
  const m=match([row(0,{trades:[trade(5,'no',4700),trade(40,'yes',5100)]})]);
  const r=lab.replay(m,lab.rules.find(x=>x.id==='short'));
  assert.equal(r.exposed,1);
  assert.ok(r.net<0);
});
test('a plain simulator rerun produces a diagnosis, never a false full return',()=>{
  const s=paper.run({windows:[row(0,{trades:[trade(4,'no',4700)]})],
    unresolved:[{time:60,ticker:'m',bid:4700,ask:5100,reason:'Missing exit quote'}]});
  const note=lab.diagnose(s);
  assert.equal(note.fullNet,null);
  assert.equal(note.missing,1);
  assert.equal(note.exposed,1);
  assert.equal(note.guardEntries,0);
  assert.match(note.next,/inventory|unmatched/i);
});
