'use strict';
// Event replay. Prices in $0.0001, quantities in 0.01 contracts, cash in millionths of a dollar.
const Paper=(()=>{
  const defaults={size:10,queue:50,delay:1000,slip:1,spread:2,strict:false,budget:10};
  const money=n=>Math.round(n*1e6)/1e6;
  const dollars=micros=>micros/1e6;
  // Direct-member balances settle on a 100-microdollar grid. A resting leg
  // owns its rounding credit. Each liquidation is a new, single-fill order.
  function fees(price,qty,bps,buyOrder=null){
    const trade=Math.ceil(price*(10000-price)*qty*bps/1e8);
    const revenue=(buyOrder?-1:1)*price*qty;
    const change=revenue-trade;
    const rounding=change-100*Math.floor(change/100);
    if(!buyOrder)return trade+rounding;
    buyOrder.credit+=rounding;
    const rebate=100*Math.floor(Math.min(buyOrder.credit,trade+rounding)/100);
    buyOrder.credit-=rebate;
    return trade+rounding-rebate;
  }

  function simulate(w,opt,makerBps=175){
    if(![0,175].includes(makerBps))throw new Error('Unsupported maker rate');
    const legs=[
      {name:'YES',limit:w.bid,qty:0,ahead:opt.queue*100,credit:0},
      {name:'NO',limit:10000-w.ask,qty:0,ahead:opt.queue*100,credit:0}
    ];
    let stale=false,maker=0;
    const fills=[];
    for(const [us,price,volume,side,id] of w.trades){
      if(us<0||us>=60000000)continue;
      // NO takers sell into a resting YES bid. YES takers hit the opposite bid.
      const leg=legs[side==='no'?0:1];
      const execution=side==='no'?price:10000-price;
      if(execution>leg.limit)continue;
      const through=execution<leg.limit;
      if(us<opt.delay*1000){
        if(through){stale=true;break;}
        continue;
      }
      if(opt.strict&&!through)continue;
      if(through)leg.ahead=0;
      const ahead=Math.min(leg.ahead,volume);
      leg.ahead-=ahead;
      const qty=Math.min(opt.size*100-leg.qty,volume-ahead);
      if(!qty)continue;
      leg.qty+=qty;
      const fee=fees(leg.limit,qty,makerBps,leg);
      maker+=fee;
      fills.push({id,us,side:leg.name,qty:qty/100,price:leg.limit,tradePrice:price,
                  printQty:volume/100,through,fee:dollars(fee)});
      if(legs.every(l=>l.qty===opt.size*100))break;
    }
    const [yes,no]=legs;
    const paired=Math.min(yes.qty,no.qty),left=Math.abs(yes.qty-no.qty);
    const residual=yes.qty>no.qty?yes:no;
    const closePrice=left?Math.max(0,(residual===yes?w.closeBid:10000-w.closeAsk)-opt.slip*100):null;
    const pairGross=paired*(w.ask-w.bid);
    const exitGross=left?(closePrice-residual.limit)*left:0;
    const taker=left?fees(closePrice,left,700):0;
    return {ticker:w.ticker,label:w.label,time:w.time,bid:w.bid,ask:w.ask,closeBid:w.closeBid,closeAsk:w.closeAsk,
      stale,fills,yes:yes.qty/100,no:no.qty/100,paired:paired/100,left:left/100,
      closePrice,inventory:left?residual.name:null,pairGross:dollars(pairGross),exitGross:dollars(exitGross),
      maker:dollars(maker),taker:dollars(taker),net:dollars(pairGross+exitGross-maker-taker)};
  }

  function signal(sample,time){
    if(!sample||!Number.isSafeInteger(sample.frameMs)||!Number.isSafeInteger(sample.availableMs)||
      sample.frameMs>sample.availableMs||sample.availableMs>time*1000||sample.frameMs<time*1000-2000)return null;
    return ['quiet','active'].includes(sample.state)?sample.state:null;
  }

  // Revalue only the original residual. The original exit fee is replaced, never paid twice.
  function delayedExit(row,next,slip){
    if(!next)return null;
    const yes=row.inventory==='YES';
    const px=Math.max(0,(yes?next.closeBid:10000-next.closeAsk)-100*slip);
    const qty=Math.round(row.left*100);
    const pnl=(px-(yes?row.bid:10000-row.ask))*qty-fees(px,qty,700);
    return money(row.pairGross-row.maker+dollars(pnl));
  }

  const selected=(r,opt)=>!opt.ticker||r.ticker===opt.ticker;
  function markAlternatives(byTime,rows,opt){
    const result={observed:0,missing:0,improved:0,recovered:0,worse:0,exit:0,wait:0};
    for(const r of rows){
      const w=byTime.get(r.ticker+'@'+r.time);
      r.motion=signal(w.motion,r.time);
      r.exitMotion=signal(w.exitMotion,r.time+60);
      r.later=null;
      if(!r.left||r.net>=0)continue;
      r.later=delayedExit(r,byTime.get(r.ticker+'@'+(r.time+60)),opt.slip);
      if(!selected(r,opt))continue;
      if(r.later==null){result.missing++;continue;}
      result.observed++;
      if(r.later>=0)result.recovered++;
      if(r.later>r.net)result.improved++;
      if(r.later<r.net)result.worse++;
      result.exit=money(result.exit+r.net);
      result.wait=money(result.wait+r.later);
    }
    return result;
  }

  // Diagnostic only. Use a trade in [fill + 3s, fill + 5s], including the
  // following minute only when its tape also reconciles for this ticker.
  function postFill(rows,byTime){
    let total=0,observed=0,adverse=0,sum=0;
    for(const r of rows){
      for(const f of r.fills){
        const qty=Math.round(f.qty*100);
        total+=qty;
        const target=f.us+5000000;
        const offset=target>=60000000?60:0;
        const w=byTime.get(r.ticker+'@'+(r.time+offset));
        f.move5s=null;
        if(!w)continue;
        let last=null;
        for(const seconds of (offset?[0,60]:[0])){
          const part=byTime.get(r.ticker+'@'+(r.time+seconds));
          for(const [us,yes,,,id] of part.trades){
            const dt=us+seconds*1000000;
            if(dt>target)break;
            if(dt>=target-2000000)last={dt,yes,id};
          }
        }
        if(!last)continue;
        const change=(f.side==='YES'?last.yes:10000-last.yes)-f.price;
        f.move5s=change/100;
        f.markTradeId=last.id;
        f.markDelayUs=last.dt-f.us;
        observed+=qty;
        if(change<0)adverse+=qty;
        sum+=change*qty;
      }
    }
    return {observedQty:observed/100,totalQty:total/100,adverseQty:adverse/100,
            meanCents:observed?money(sum/(observed*100)):null};
  }

  // Stress the average by deleting the single most profitable fixture.
  function evidence(prior,amount){
    const markets=new Map();
    let total=0;
    for(const p of prior){
      const v=amount(p);
      markets.set(p.ticker,money((markets.get(p.ticker)||0)+v));
      total=money(total+v);
    }
    return prior.length>=20&&markets.size>=3&&money(total-Math.max(0,...markets.values()))>0;
  }

  function policy(rows,opt,vision){
    let cost=0,net=0,entered=0,held=0,unpriced=0,free=0,matched=0,filled=0;
    const reasons={};
    for(const r of rows){
      const visible=selected(r,opt);
      if(visible&&r.motion)matched++;
      // Worst unpaired stake plus both sides' maximum maker charges including
      // rounding at 0.01-contract precision, and one exit rounding increment.
      const reserve=money(opt.size*(Math.max(r.bid,10000-r.ask)/10000+2*(.004375+.01))+.0001);
      let reason=null;
      if(r.time<free)reason='Position pending';
      else if(cost+reserve>opt.budget)reason='Loss limit';
      else if(vision&&!r.motion)reason='No aligned video';
      else if(vision&&r.motion!=='quiet')reason='Court in motion';
      const eligible=p=>p.time+120<=r.time&&p.ticker!==r.ticker&&
        (!vision||p.motion==='quiet')&&Math.floor((p.ask-p.bid)/100)===Math.floor((r.ask-r.bid)/100);
      const history=reason?[]:rows.filter(eligible);
      const past=history.filter(p=>p.fills?.length);
      let recovery=false;
      if(!reason){
        const losses=past.filter(p=>p.left&&p.net<0&&(!vision||p.exitMotion==='quiet'));
        const recovered=losses.filter(p=>p.later!=null&&p.later>=0);
        recovery=recovered.length>losses.length/2&&losses.every(p=>p.later!=null)&&
          evidence(losses,p=>p.later);
        const immediate=evidence(past,p=>p.net);
        const withWait=recovery&&evidence(past,p=>p.net<0&&p.left&&(!vision||p.exitMotion==='quiet')?p.later:p.net);
        if(!immediate&&!withWait)reason=past.length<20||new Set(past.map(p=>p.ticker)).size<3?
          'Insufficient history':'No positive edge';
        else if(history.some(p=>p.reason))reason='Incomplete history';
      }
      if(vision){
        r.decision=reason||'Enter';
        r.priorFills=past.length;
        r.reserve=reserve;
        r.guardedNet=0;
        r.hold=false;
      }else{
        r.marketDecision=reason||'Enter';
        r.marketPriorFills=past.length;
        r.marketNet=0;
        r.marketHold=false;
      }
      if(reason){
        if(visible)reasons[reason]=(reasons[reason]||0)+1;
        continue;
      }
      if(visible){
        entered++;
        if(r.fills?.length)filled++;
      }
      // At the first exit, any extension depends solely on earlier evidence,
      // the current liquidation value and the video already available then.
      const wait=!!(r.left&&r.net<0&&recovery&&(!vision||r.exitMotion==='quiet'));
      if(visible&&wait)held++;
      const outcome=wait?r.later:r.net;
      free=outcome==null?Infinity:r.time+(wait?120:60);
      if(vision){r.hold=wait;r.guardedNet=outcome;}
      else{r.marketHold=wait;r.marketNet=outcome;}
      if(outcome==null){if(visible)unpriced++;continue;}
      cost=money(cost+Math.max(0,-outcome));
      if(visible)net=money(net+outcome);
    }
    return {entered,filled,held,unpriced,net:unpriced?null:net,lossUsed:cost,matched,reasons};
  }

  function run(input,options={}){
    const opt={...defaults,...options};
    for(const [name,min,max] of [['size',1,1000],['queue',0,100000],['delay',0,59999],['slip',0,99],['spread',1,99],['budget',1,10000]]){
      if(!Number.isInteger(opt[name])||opt[name]<min||opt[name]>max)throw new Error('Invalid '+name);
    }
    if(typeof opt.strict!=='boolean')throw new Error('Invalid strict mode');
    const wide=w=>w.ask-w.bid>=opt.spread*100;
    const byTime=new Map(input.windows.map(w=>[w.ticker+'@'+w.time,w]));
    const priced=input.windows.filter(wide).map(w=>simulate(w,opt));
    const recovery=markAlternatives(byTime,priced,opt);
    const gaps=(input.unresolved||[]).filter(wide).map(w=>({
      ticker:w.ticker,label:w.label,time:w.time,bid:w.bid,ask:w.ask,reason:w.reason,
      motion:signal(w.motion,w.time),fills:null,net:null
    }));
    // Both policies always see the same opportunity set and share a single
    // chronological budget within each policy, even in a one-match view.
    const universe=priced.concat(gaps).sort((a,b)=>a.time-b.time||a.ticker.localeCompare(b.ticker));
    const guard={...policy(universe,opt,true),marketOnly:policy(universe,opt,false),recovery};
    const view=universe.filter(r=>selected(r,opt));
    const rows=view.filter(r=>!r.reason),unresolved=view.filter(r=>r.reason);
    const movement=postFill(rows,byTime);
    const sums={pairGross:0,exitGross:0,maker:0,taker:0,net:0,paired:0,left:0};
    let filled=0,balanced=0,exposed=0,partial=0,stale=0,drawdown=0,peak=0;
    for(let i=0;i<rows.length;i++){
      const row=rows[i];
      if(row.stale)stale++;
      if(row.fills.length){
        filled++;
        if(row.left)exposed++;else balanced++;
        if([row.yes,row.no].some(x=>x>0&&x<opt.size))partial++;
      }
      for(const field of Object.keys(sums))sums[field]=money(sums[field]+row[field]);
      row.cumulative=sums.net;
      // Only measure drawdown after all markets with the same exit time are marked.
      if(rows[i+1]?.time!==row.time){
        peak=Math.max(peak,sums.net);
        drawdown=Math.max(drawdown,money(peak-sums.net));
      }
    }
    return {options:opt,candidates:view.length,windows:rows.length,unresolved,
      baselineNet:unresolved.length?null:sums.net,filled,balanced,exposed,partial,stale,drawdown,
      ...sums,guard,movement,rows};
  }
  return {run,simulate,defaults};
})();

if(typeof module!=='undefined'&&module.exports){
  module.exports=Paper;
  if(require.main===module){
    const fs=require('node:fs'),path=require('node:path');
    const data=JSON.parse(fs.readFileSync(path.join(__dirname,'output/paper-input.json'),'utf8'));
    const options=process.argv[2]?JSON.parse(process.argv[2]):{};
    const result=Paper.run(data,options);
    result.review=require('./lab.cjs').diagnose(result);
    const {rows,unresolved,...stats}=result;
    fs.writeFileSync(path.join(__dirname,'output/paper-study.json'),JSON.stringify(result,null,2));
    console.log({...stats,unpricedCandidates:unresolved.length});
  }
}
