// The browser and the offline command use the same execution model.
(()=>{
  const data=db.paper;
  const usd=v=>(v<0?'−':'')+'$'+Math.abs(v).toFixed(2);
  const tick=v=>cents(v/100);
  const date=t=>stamp(t*1000).slice(5,16);
  const tone=n=>n<0?'loss':n>0?'win':'';
  const controls=['spread','sizeSim','delay','queue','slip','simMarket','budget'];
  let study,mark,point;
  const entries=data.windows.concat(data.unresolved||[]).sort((a,b)=>a.time-b.time);
  if(!entries.length){
    text('simScope','No historical quotes available. Collect the historical quotes and trades, then rebuild the dashboard.');
    $('simBody').hidden=true;$('paperExport').disabled=true;return;
  }
  text('simScope','Kalshi ATP · '+count(data.prints)+' recorded trades · Simulated orders only');
  text('simCoverage','Across all spreads and fixtures, '+count(data.windows.length)+' minutes matched the recorded volume. Unpriced minutes include '+data.gaps+' without a consecutive quote, '+data.missing+' without trade coverage and '+data.mismatch+' with a volume mismatch.');
  const markets=new Map();
  for(const w of entries)if(!markets.has(w.ticker))markets.set(w.ticker,date(w.time).slice(0,5)+' · '+w.label);
  for(const [key,name] of markets)$('simMarket').add(new Option(name,key));
  const details=g=>Object.entries(g.reasons).map(([label,n])=>label+' ('+n+')').join(' · ');
  function risk(s){
    const g=s.guard,m=g.marketOnly,r=g.recovery;
    const outcome=v=>v==null?'Unpriced':usd(v);
    text('riskHeadline',(g.entered?g.entered+' entered':'No entries')+' · '+outcome(g.net)+' net');
    text('riskReasons',[details(g),g.held+' extended',usd(g.lossUsed)+' of '+usd(s.options.budget)+' used across all matches'].filter(Boolean).join(' · '));
    text('riskHistory',['Market only',m.entered+' entered',details(m),m.entered?outcome(m.net)+' net':''].filter(Boolean).join(' · '));
    text('recoveryHeadline',r.observed?r.recovered+' of '+r.observed+' reached break-even or better':'No comparable losing exits');
    text('recoveryNote',(r.observed?'Exit at 60s '+usd(r.exit)+' · Wait until 120s '+usd(r.wait)+'. '+r.improved+' improved and '+r.worse+' worsened. ':'')+r.missing+' lacked a follow-up quote.');
    $('inspectRecovery').hidden=!r.recovered;
    const v=data.vision?.test;
    text('motionNote',v?'Separate video experiment across '+data.vision.clips+' archived clips. On '+v.matches.length+' held-out matches, '+v.usable+' of '+v.total+' samples were usable. Motion flagged '+v.tp+' of '+(v.tp+v.fn)+' serves or swings in the following second, with '+v.fp+' false alarms. This test measures court activity. Its relationship with market losses remains unverified.':'No validated motion study is available. Video-dependent entries stay off.');
  }
  function coverage(s){
    const n=s.unresolved.length,m=s.movement;
    text('coverageNote',count(s.windows)+' of '+count(s.candidates)+' qualifying minutes priced. '+
      (n?n+' unpriced. The chart and totals cover priced minutes only. The full result is unknown.':''));
    $('missingPanel').hidden=!n;
    text('missingSummary','Inspect '+n+' unpriced '+(n===1?'minute':'minutes'));
    $('missingRows').replaceChildren();
    for(const w of s.unresolved){
      const tr=$('missingRows').insertRow();
      for(const value of [w.label,date(w.time),tick(w.ask-w.bid),w.reason,w.decision,w.marketDecision]){
        tr.insertCell().textContent=value;
      }
    }
    text('moveNote',m.meanCents==null?'No fresh trade prices available five seconds after a fill.':
      'At five seconds, fresh trades covered '+count(m.observedQty)+' of '+count(m.totalQty)+
      ' simulated contracts ('+(100*m.observedQty/m.totalQty).toFixed(1)+'%). Average price change '+gap(m.meanCents)+
      ' per covered contract. These trade prices may be unavailable for an exit.');
  }
  $('inspectRecovery').onclick=()=>{
    $('paperFilter').value='recovered';ledger();
    $('simDetail').scrollIntoView({block:'center'});
  };
  function draw(){
    const el=$('equity'),rows=study.rows;
    el.replaceChildren();
    const add=(name,attrs,label)=>{
      const e=document.createElementNS('http://www.w3.org/2000/svg',name);
      for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
      if(label!=null)e.textContent=label;
      el.append(e);return e;
    };
    const lo=rows.reduce((n,r)=>Math.min(n,r.cumulative),0);
    const hi=rows.reduce((n,r)=>Math.max(n,r.cumulative),0);
    const span=hi-lo||1;
    if(!rows.length)return;
    const x=i=>84+530*i/Math.max(1,rows.length);
    const y=n=>14+166*(hi-n)/span;
    for(let i=0;i<5;i++){
      const value=hi-i*span/4;
      add('line',{x1:84,x2:614,y1:y(value),y2:y(value),stroke:'#345377'});
      add('text',{x:76,y:y(value)+4,'text-anchor':'end'},usd(value));
    }
    let d='M84 '+y(0);
    rows.forEach((r,i)=>{d+=' L'+x(i+1)+' '+y(r.cumulative)});
    add('path',{d:d+' L614 '+y(0)+' Z',fill:'#51bded',opacity:.14});
    add('path',{d,fill:'none',stroke:'#76d7ff','stroke-width':2.8,class:'curve','stroke-linejoin':'round'});
    mark=add('line',{y1:7,y2:187,stroke:'#e8ff68','stroke-dasharray':'4 4'});
    const dot=add('circle',{r:5,fill:'#e8ff68',stroke:'#0e2749','stroke-width':2});
    point=i=>{
      mark.setAttribute('x1',x(i+1));mark.setAttribute('x2',x(i+1));
      dot.setAttribute('cx',x(i+1));dot.setAttribute('cy',y(rows[i].cumulative));
    };
    el.onclick=e=>{
      const pos=new DOMPoint(e.clientX,e.clientY).matrixTransform(el.getScreenCTM().inverse());
      const i=Math.round((pos.x-84)*rows.length/530)-1;
      choose(Math.max(0,Math.min(rows.length-1,i)));
    };
  }
  function inspectMinute(i){
    const r=study.rows[i];
    if(!r)return;
    $('simDetail').hidden=false;
    $('simStep').value=i;point(i);
    text('markInfo',date(r.time)+' UTC · Window '+(i+1)+' / '+study.windows+' · Total '+usd(r.cumulative));
    text('fillTime',date(r.time)+' UTC');text('fillName',r.label);text('fillNet',usd(r.net));
    text('fillState',r.stale?'Skipped':r.left?'Exposed':r.paired?'Balanced':'No fill');
    text('fillPrices','YES '+tick(r.bid)+' · NO '+tick(10000-r.ask));
    text('orderDecision','Guarded · '+r.decision+(r.hold?' · Held one extra minute':'')+'. Market only · '+r.marketDecision+
      (r.marketPriorFills?' ('+r.marketPriorFills+' prior filled minutes)':'')+'. Estimated risk reserve '+usd(r.reserve)+'.');
    const list=$('fillList');list.replaceChildren();
    const receipt=(title,desc)=>{
      const item=tag(list,'div',null,'receipt');
      tag(item,'b',title);tag(item,'p',desc);
    };
    if(r.stale){
      receipt('No fill · entry skipped','A trade crossed a limit during the entry delay. Both quotes were withheld.');
      return;
    }
    if(!r.fills.length){
      receipt('No fill','No qualifying trade volume reached the simulated orders.');
      return;
    }
    for(const f of r.fills){
      receipt('+'+(f.us/1e6).toFixed(3)+'s · '+f.qty+' '+f.side+' at '+tick(f.price),
        'Trade of '+count(f.printQty)+' at '+tick(f.tradePrice)+' YES · '+(f.through?'Through the limit':'At the limit')+
        ' · 5s change '+(f.move5s==null?'unavailable':gap(f.move5s)+' from a trade '+(f.markDelayUs/1e6).toFixed(3)+'s later'));
    }
    if(r.paired)receipt('Paired · '+count(r.paired)+' contracts',usd(r.pairGross)+' gross spread earned.');
    if(r.left)receipt('Exit · '+count(r.left)+' '+r.inventory+' at '+tick(r.closePrice),
      'Next YES bid / ask '+tick(r.closeBid)+' / '+tick(r.closeAsk)+' · '+usd(r.exitGross)+' before fees.');
    receipt('Estimated fees',usd(r.maker)+' for entry · '+usd(r.taker)+' for exit');
    if(r.left&&r.net<0)receipt('One minute later',r.later==null?'Follow-up unavailable.':'Closing the same position then would have produced '+usd(r.later)+' after fees. This outcome was unknown at entry.');
  }
  function choose(i){
    if(!study.rows[i])return;
    if($('paperFilter').value!=='all'){
      $('paperFilter').value='all';ledger(i);return;
    }
    const row=$('ledger').rows[i];
    if(!row)return;
    row.click();
    row.closest('.scroll').scrollTop=Math.max(0,row.offsetTop-112);
  }
  function ledger(selected){
    const f=$('paperFilter').value;
    const tbody=$('ledger');tbody.replaceChildren();
    let current=null;
    for(const [i,r] of study.rows.entries()){
      if(f==='entered'&&r.decision!=='Enter'||f==='loss'&&!(r.left&&r.net<0)||
         f==='recovered'&&!(r.later!=null&&r.later>=0))continue;
      if(f==='open'&&!r.left||f==='balanced'&&(!r.paired||r.left)||f==='quiet'&&r.fills.length||
         f==='partial'&&![r.yes,r.no].some(q=>q>0&&q<study.options.size))continue;
      const tr=pick('ledger',r.label,date(r.time),[tick(r.ask-r.bid),count(r.yes),count(r.no),usd(r.net)],()=>inspectMinute(i));
      tr.lastChild.className=tone(r.net);
      if(selected===i)current=tr;
    }
    $('emptyLedger').hidden=!!tbody.rows.length;
    $('simDetail').hidden=!tbody.rows.length;
    if(tbody.rows.length){
      const focus=current||tbody.rows[0];
      focus.click();
      tbody.closest('.scroll').scrollTop=current?Math.max(0,focus.offsetTop-112):0;
    }
  }
  function refresh(){
    const strict=$('queue').value==='strict';
    study=Paper.run(data,{size:+$('sizeSim').value,spread:+$('spread').value,slip:+$('slip').value,
      queue:strict?0:+$('queue').value,strict,delay:+$('delay').value,ticker:$('simMarket').value,budget:+$('budget').value});
    const s=study;
    risk(s);
    coverage(s);
    stats('paperStats',[
      ['Net on priced minutes',s.windows?usd(s.net):'—','After estimated fees'],
      ['Windows with fills',s.filled+' / '+s.windows,s.stale+' skipped during entry'],
      ['Exposed at exit',s.exposed,s.balanced+' balanced windows'],
      ['Max drawdown',s.windows?usd(s.drawdown):'—','From prior peak']
    ]);
    $('paperStats').querySelector('b').className=tone(s.net);
    $('breakdown').replaceChildren();
    for(const [label,n] of [['Paired spread',s.pairGross],['Unmatched inventory',s.exitGross],
                           ['Maker fees',-s.maker],['Exit fees',-s.taker],['Net result',s.net]]){
      const row=tag($('breakdown'),'div',null,'row');
      tag(row,'span',label);tag(row,'b',s.windows?usd(n):'—',tone(n)).title=s.windows?n.toFixed(6)+' USD':'';
    }
    text('balanceNote',count(s.paired)+' pairs matched · '+count(s.left)+' contracts exited · '+s.partial+' windows with partial fills.');
    const narrow=s.rows.filter(r=>r.ask-r.bid>100&&r.closeAsk-r.closeBid===100);
    const balance=narrow.filter(r=>r.paired&&!r.left).length;
    const exposure=narrow.filter(r=>r.left).length;
    text('simInsight',narrow.length?'The spread narrowed to 1¢ in '+narrow.length+' windows. '+balance+' ended balanced, '+exposure+' left exposure and '+(narrow.length-balance-exposure)+' had no fill. Those windows contributed '+usd(narrow.reduce((a,r)=>a+r.net,0))+' after costs.':'No wider spreads returned to 1¢ in this selection.');
    $('simStep').disabled=!s.windows;
    $('simStep').max=Math.max(0,s.windows-1);
    $('equity').onclick=null;
    draw();text('markInfo',s.windows?'Select a window to inspect it.':'No eligible windows.');
    $('paperFilter').value='all';
    ledger(s.windows-1);
  }
  $('simStep').oninput=()=>choose(+$('simStep').value);
  $('paperFilter').onchange=()=>ledger();
  for(const id of controls)$(id).onchange=refresh;
  $('paperReset').onclick=()=>{
    for(const id of controls)$(id).selectedIndex=Math.max(0,Array.from($(id).options).findIndex(o=>o.defaultSelected));
    refresh();
  };
  $('paperExport').onclick=()=>{
    const a=document.createElement('a');
    a.download='courtedge-paper-replay.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify(study,null,2)],{type:'application/json'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  refresh();
})();
