'use strict';
const $=id=>document.getElementById(id);
const db=JSON.parse($('data').textContent);
const count=n=>n.toLocaleString('en-US');
const stamp=ms=>new Date(Number(ms)).toISOString().slice(0,19).replace('T',' ')+' UTC';
const cents=x=>x==null?'—':Number(x.toFixed(2))+'¢';
const price=p=>p==null?'—':cents(p*100);
const gap=x=>x==null?'—':(x>0?'+':'')+cents(x);
const text=(id,value)=>$(id).textContent=value;
function tag(parent,type,value,css){
  const node=document.createElement(type);
  if(css)node.className=css;
  if(value!=null)node.textContent=value;
  parent.append(node);
  return node;
}
function stats(id,values){
  $(id).replaceChildren();
  for(const [label,value,note] of values){
    const box=tag($(id),'div',null,'stat');
    tag(box,'span',label);tag(box,'b',value);tag(box,'small',note);
  }
}
function selectTab(name){
  for(const b of document.querySelectorAll('nav button')){
    const yes=name===b.dataset.tab;
    b.classList.toggle('active',yes);
    b.setAttribute('aria-pressed',String(yes));
    $(b.dataset.tab).hidden=!yes;
  }
  $('film').pause();
  $('sessionVideo').pause();
  $('sessionExport').hidden=name!=='sessions';
  $('marketExport').hidden=name==='paper'||name==='sessions';
  $('paperExport').hidden=name!=='paper';
  if(name==='paper'){
    const active=$('ledger').querySelector('.active');
    if(active)active.closest('.scroll').scrollTop=Math.max(0,active.offsetTop-112);
  }
}
const navButtons=Array.from(document.querySelectorAll('nav button'));
for(const button of navButtons){
  button.onclick=()=>{
    selectTab(button.dataset.tab);
    history.replaceState(null,'','#'+button.dataset.tab);
  };
}
function openSection(){
  const section=navButtons.find(b=>b.dataset.tab===location.hash.slice(1).split('/')[0]);
  selectTab(section?.dataset.tab||'markets');
}
window.addEventListener('hashchange',openSection);
openSection();
function pick(id,name,details,values,onSelect){
  const row=$(id).insertRow();row.className='pick';
  const first=row.insertCell();
  tag(first,'button',name);
  if(details)tag(first,'small',details);
  for(const value of values)row.insertCell().textContent=value;
  row.onclick=()=>{
    for(const other of $(id).rows)other.classList.toggle('active',row===other);
    onSelect();
  };
  return row;
}
const pair=b=>price(b.bid)+' / '+price(b.ask);
const conflict=r=>r.settlement.startsWith('Different');
function settlementNote(r){
  const clauses={
    'Different walkover payouts':'Kalshi specifies 50¢ per contract. Polymarket uses the last fair market price.',
    'Different cancellation payouts':'Kalshi uses a fair price. Polymarket specifies a 50–50 payout for cancellation before play.'
  };
  const schedule=r.scheduledMs==null?'Schedule unavailable.':
    (r.time<r.scheduledMs?'Captured before the scheduled start.':'Captured at or after the scheduled start. Play unconfirmed.');
  return r.settlement+'. '+(clauses[r.settlement]||'Review both sets of terms before comparing payouts.')+' '+schedule;
}
function inspect(r){
  text('stamp',stamp(r.time));text('fixture',r.title);text('flag',r.flag==='Comparable'?'Prices only':r.flag);
  text('terms',settlementNote(r));
  text('raw',gap(r.raw));text('net',gap(r.net));text('size','Modeled · '+r.qty+' pairs');
  const [k,p0,p1]=r.books;
  let info='No complete pair of opposing asks.';
  if(r.route!=null){
    const kAsk=r.route?1-k.bid:k.ask,other=r.route?p0:p1;
    const kSize=r.route?k.bid_size:k.ask_size;
    const depth=Math.min(kSize,other.ask_size);
    info='100¢ − '+price(kAsk)+' Kalshi '+(r.route?'NO':'YES')+' on '+r.names[0]+' − '+price(other.ask)+' on '+other.outcome+'. Displayed size '+depth+(depth===1?' pair.':' pairs.');
  }
  text('math',info);
  $('books').replaceChildren();
  for(const s of r.books){
    const tr=$('books').insertRow(),cell=tr.insertCell();
    cell.textContent=s.outcome;tag(cell,'small',s.venue);
    for(const n of [price(s.bid),price(s.ask),s.ask_size==null?'—':count(s.ask_size)])tr.insertCell().textContent=n;
  }
  const ages=[p0,p1].map(p=>p.source_ms==null?'unknown':count(r.time-p.source_ms)+' ms');
  text('latency','Collection took '+count(r.span)+' ms. Polymarket quote ages at capture were '+ages.join(' and ')+
    ' in the order shown. Kalshi supplied no book timestamp. Both prices can change before a second fill.');
  $('sizes').replaceChildren();
  for(const [qty,paths] of Object.entries(r.sizes)){
    const side=paths.find(p=>p.kSide===r.route);
    if(!side)continue;
    const tr=$('sizes').insertRow();
    for(const n of [qty,cents(side.avgCost),cents(side.fee),side.blocked||gap(side.net)])tr.insertCell().textContent=n;
  }
  $('sizeTest').hidden=!$('sizes').rows.length;
  const rawPath=r.sizes[r.qty]?.find(p=>p.kSide===r.route);
  let note='Costs and fees are per pair.';
  if(rawPath?.blocked==='Below $1 floor')note+=' The Polymarket side costs $'+Number(rawPath.polySpend.toFixed(5))+' for '+r.qty+' pairs, below the $1 model floor.';
  if(r.netRoute!=null&&r.netRoute!==r.route)note+=' The modeled gap above uses the opposite direction.';
  if(r.minimums?.[1-r.route]==null)note+=' The share minimum was unavailable for this capture.';
  else note+=' Polymarket reported a '+r.minimums[1-r.route]+'-share minimum.';
  text('routeNote',note);
  text('kr',[r.kPrimary,r.kRules].filter(Boolean).join(' '));text('pr',r.pRules);
  $('kalshi').href='https://external-api.kalshi.com/trade-api/v2/markets/'+encodeURIComponent(k.contract);
  $('poly').href='https://polymarket.com/event/'+encodeURIComponent(r.slug);
}
function displayBatch(){
  const rows=db.batches[$('batch').value]||[];
  const valid=rows.filter(r=>r.flag==='Comparable');
  const positive=rows.filter(r=>r.raw>0);
  const paused=rows.filter(r=>r.flag==='Trading paused');
  stats('liveStats',[['Matched fixtures',rows.length,'Exact player pairs'],['Raw gaps above zero',positive.length,'Before depth or fees'],['Price comparisons',valid.length,'Status, timing and depth'],['Positive after fees',valid.length?valid.filter(r=>r.net>0).length:'—','Modeled observations']]);
  $('warning').hidden=false;
  if(!rows.length)text('warning','No books collected. Run the public market collector and refresh the report.');
  else if(paused.length===rows.length)text('warning','Kalshi reported tennis trading paused throughout this capture. All displayed gaps are excluded, even when both books show prices.');
  else if(!valid.length)text('warning','No observation passed the checks. Earlier captures without a verified exchange status are excluded.');
  else text('warning','Price comparisons only. '+valid.filter(conflict).length+' of '+valid.length+' have different payout rules. Settlement equivalence remains unverified for the rest.');
  for(const tr of $('captureRows').rows)tr.classList.toggle('active',tr.dataset.batch===$('batch').value);
  const filter=$('filter').value;
  const visible=rows.filter(r=>filter==='all'||(filter==='raw'?r.raw>0:filter==='conflict'?conflict(r):r.flag==='Comparable'));
  visible.sort((a,b)=>(b.raw??-Infinity)-(a.raw??-Infinity));
  $('quotes').replaceChildren();
  for(const row of visible){
    const [k,p]=row.books;
    pick('quotes',row.names[0],'vs '+row.names[1],[pair(k),pair(p),gap(row.raw),gap(row.net)],()=>inspect(row));
  }
  $('empty').hidden=!!visible.length;$('inspector').hidden=!visible.length;
  $('quotes').rows[0]?.click();
}
const all=Object.values(db.batches).flat();
const opened=all.filter(r=>r.status==='Open');
const passed=opened.filter(r=>r.flag==='Comparable');
$('allBatches').hidden=!all.length;
text('allSummary','Compare all '+Object.keys(db.batches).length+' captures · '+all.length+' observations across '+new Set(all.map(r=>r.event)).size+' fixtures');
text('allNote',opened.length+' observations across '+new Set(opened.map(r=>r.event)).size+' fixtures with Kalshi trading open. '+opened.filter(r=>r.raw>0).length+' had a positive raw gap. Of '+passed.length+' price comparisons, '+passed.filter(r=>r.net>0).length+' had a positive modeled gap and '+passed.filter(conflict).length+' had different payout terms. The remaining terms are unverified. Repeated observations count separately.');
for(const s of db.sizeStats){
  const tr=$('sizeStats').insertRow();
  for(const n of [s.pairs,s.observations,gap(s.median),gap(s.best),s.aboveZero,s.excludedByFloor])tr.insertCell().textContent=n;
}
for(const key of Object.keys(db.batches).sort().reverse()){
  $('batch').add(new Option(stamp(key),key));
  const rows=db.batches[key],valid=rows.filter(r=>r.flag==='Comparable');
  const tr=pick('captureRows',stamp(key).slice(0,19),null,[
    [...new Set(rows.map(r=>r.status))].join(', '),rows.length,rows.filter(r=>r.raw>0).length,
    valid.length,valid.length?valid.filter(r=>r.net>0).length:'—'
  ],()=>{
    $('batch').value=key;$('filter').value='all';displayBatch();
  });
  tr.dataset.batch=key;
}
$('batch').onchange=$('filter').onchange=displayBatch;
displayBatch();

function svg(type,attrs,label){
  const node=document.createElementNS('http://www.w3.org/2000/svg',type);
  for(const [key,value] of Object.entries(attrs))node.setAttribute(key,value);
  if(label!=null)node.textContent=label;
  $('chart').append(node);return node;
}
function plot(entry){
  $('chart').replaceChildren();
  const data=entry.data,first=data[0][0],last=data.at(-1)[0];
  const spread=row=>Math.round((row[2]-row[1])*10000)/100;
  const max=Math.max(4,...data.map(spread));
  const x=t=>42+600*(t-first)/Math.max(1,last-first);
  const y=p=>239-209*p/max;
  text('historicTitle',entry.label);
  for(let i=0;i<=4;i++){
    const v=max*i/4;
    svg('line',{x1:42,y1:y(v),x2:642,y2:y(v),stroke:'#345377'});
    svg('text',{x:5,y:y(v)+4},cents(v));
    const t=first+(last-first)*i/4;
    svg('text',{x:x(t),y:263,'text-anchor':'middle'},stamp(t*1000).slice(11,16));
  }
  const width=Math.max(1,Math.min(16,31000/(last-first||60)));
  for(const d of data){
    svg('rect',{x:x(d[0])-width/2,y:y(spread(d)),width,height:239-y(spread(d)),fill:spread(d)>=2?'#e8ff68':'#51bded'});
  }
  const marker=svg('line',{y1:20,y2:240,stroke:'white','stroke-width':1.5});
  const update=()=>{
    const row=data[Number($('time').value)];
    marker.setAttribute('x1',x(row[0]));marker.setAttribute('x2',x(row[0]));
    text('tick',stamp(row[0]*1000)+' · Bid '+price(row[1])+' · Ask '+price(row[2])+' · Spread '+cents(spread(row))+' · Volume '+count(row[3]));
  };
  $('time').max=data.length-1;
  $('time').value=data.findIndex(r=>spread(r)===Math.max(...data.map(spread)));
  $('time').oninput=update;
  $('chart').onclick=e=>{
    const point=new DOMPoint(e.clientX,e.clientY).matrixTransform($('chart').getScreenCTM().inverse());
    $('time').value=data.reduce((best,d,i)=>Math.abs(x(d[0])-point.x)<Math.abs(x(data[best][0])-point.x)?i:best,0);
    update();
  };
  update();
}
const h=db.stats;
stats('historicStats',[['Matches',Object.keys(db.history).length,'Kalshi ATP singles'],['Two-sided closes',count(h.observed),'Across all matches'],['One-cent spread',h.observed?(h.one/h.observed*100).toFixed(1)+'%':'—',count(h.one)+' observations'],['Back to 1¢ in a minute',h.followed?(100*h.returns/h.followed).toFixed(1)+'%':'—',h.returns+' of '+h.followed+' wider closes']]);
for(const [ticker,entry] of Object.entries(db.history)){
  const mean=entry.data.reduce((x,r)=>x+r[2]-r[1],0)/entry.data.length;
  pick('historyRows',entry.label.split(' vs ')[0],'vs '+entry.label.split(' vs ')[1],[entry.data.length,price(mean)],()=>plot(entry));
}
$('historyRows').rows[0]?.click();
text('historyNote','Yellow bars show spreads of at least two cents. Blank minutes lack a valid two-sided close. The return statistic includes only wider quotes with a valid observation exactly one minute later. A narrowing spread does not establish that a resting order would have filled. These windows may include pre-match minutes.');

function showClip(){
  const c=db.matches[$('match').value].clips[Number($('clip').value)];
  const video=$('film');
  const a=c.audit;
  text('audit',a?a.width+' × '+a.height+' · '+a.frames+' frames · '+(a.courtFound?'Midpoint court fit found':'Midpoint court fit unavailable')+(a.extra?' · Check frame count against source':''):'');
  video.pause();video.hidden=!c.path;$('offline').hidden=!!c.path;
  if(c.path)video.src='../data/archive/'+c.path;else video.removeAttribute('src');
  $('motionSamples').hidden=!c.path;
  $('movement').replaceChildren();
  const subset={train:'Training clip',valid:'Validation clip',test:'Held-out clip'}[c.path?.split('/')[0]];
  const prompt=c.movement.length?subset+' · Select a sample to compare earlier movement with the next second of labels.':'No reliable motion sample for this segment.';
  function clearMotion(){
    text('movementInfo',prompt);
    for(const node of $('movement').children)node.setAttribute('aria-pressed','false');
  }
  for(const [ms,score,busy,event] of c.movement){
    const b=tag($('movement'),'button',(ms/1000).toFixed(1)+'s · '+(busy?'Active':'Quiet'),busy?'busy':'');
    b.onclick=()=>{
      clearMotion();b.setAttribute('aria-pressed','true');
      video.pause();video.currentTime=ms/1000;
      text('movementInfo',subset+' · '+score+' px/s of motion at 256 × 144. Next second · '+(event?'Serve or swing labeled.':'No serve or swing labeled.'));
    };
  }
  clearMotion();
  $('events').replaceChildren();
  for(const [ms,action,detail] of c.events){
    const button=tag($('events'),'button',(ms/1000).toFixed(2)+'s · '+action.replaceAll('_court_',' '));
    if(detail)button.title=detail;
    button.disabled=!c.path;
    button.onclick=()=>{clearMotion();video.pause();video.currentTime=ms/1000};
  }
}
function showMatch(){
  const m=db.matches[$('match').value];
  const cached=m.clips.filter(c=>c.path).length;
  stats('archiveStats',[['Point records',m.points.length,'Score and server'],['Video segments',m.clips.length,cached+' stored locally'],['Labeled events',count(m.clips.reduce((a,c)=>a+c.events.length,0)),'Published video labels'],['Sets completed',m.points.filter(p=>p[10]===1||p[10]===2).length,'Set winners recorded']]);
  $('clip').replaceChildren();
  m.clips.forEach((c,i)=>$('clip').add(new Option('Segment '+(i+1)+(c.path?'':' · labels'),i)));
  $('points').replaceChildren();
  for(const p of m.points){
    const names=['—',m.p1,m.p2];
    const row=$('points').insertRow();
    for(const v of [p[0],p[2],p[3]+'–'+p[4],p[5]+'–'+p[6],names[p[7]],names[p[8]]])row.insertCell().textContent=v;
  }
  $('pointTable').scrollTop=0;showClip();
}
const matches=Object.entries(db.matches).sort((a,b)=>Number(!!b[1].clips[0].path)-Number(!!a[1].clips[0].path));
for(const [key,m] of matches){
  const [year,slam]=key.split('-');
  $('match').add(new Option(year+' '+(slam==='usopen'?'US Open':'Wimbledon')+' · '+m.name,key));
}
text('scope',matches.length+' matches · '+count(matches.reduce((n,[k,m])=>n+m.points.length,0))+' point records · '+count(matches.reduce((n,[k,m])=>n+m.clips.length,0))+' annotated segments');
$('match').onchange=showMatch;$('clip').onchange=showClip;
if(matches.length)showMatch();
for(const seg of db.segments){
  const row=tag($('segments'),'div',null,'panel segment');
  const img=tag(row,'img');img.src=seg.folder+'score.png';img.alt='Scoreboard crop';
  const scope=tag(row,'div');tag(scope,'h3',(seg.start_frame/seg.fps).toFixed(1)+'–'+(seg.stop_frame/seg.fps).toFixed(1)+' s');
  tag(scope,'p',seg.candidate+' · '+seg.source_id.slice(0,8));
  const result=tag(row,'div');tag(result,'h3',seg.score_text||'No score reading');
  tag(result,'p',seg.server?'Estimated server at '+seg.server+' end':'Server unresolved');
  if(seg.replay)tag(row,'a','Open replay ↗','action').href=seg.replay;
}
