'use strict';
const $=id=>document.getElementById(id);
const profiles=JSON.parse($('profiles').textContent);
const photos=JSON.parse($('photos').textContent);
const player=$('player'),rally=$('rally'),kind=$('kind');
const distinct=values=>[...new Set(values)];
const metric=n=>n==null?'—':n.toFixed(1)+' m';
const signed=n=>n==null?'—':(n>=.05?'+':'')+metric(Math.abs(n)<.05?0:n);
function median(values){
  if(!values.length)return null;
  const ordered=values.slice().sort((a,b)=>a-b);
  return (ordered[Math.floor(values.length/2)]+ordered[Math.floor((values.length-1)/2)])/2;
}
function stats(shots){
  const mapped=shots.filter(s=>s.landing);
  const rec=shots.map(s=>s.recovery).filter(Boolean);
  const zones=[0,0,0];
  for(const s of mapped){
    const x=s.landing[0];
    zones[x < -1.37 ? 0 : x > 1.37 ? 2 : 1]++;
  }
  return {
    split:mapped.length?zones.join(' · '):'—',
    cross:mapped.length?mapped.filter(s=>s.direction==='Crosscourt').length+' / '+mapped.length:'—',
    offset:metric(median(rec.map(r=>Math.abs(r.end[0])))),
    delta:signed(median(rec.map(r=>r.towardCenter))),
    replies:rec.length
  };
}
let filtered=[], selected=0, motion=false;
function svg(parent,tag,attributes){
  const e=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [key,value] of Object.entries(attributes))e.setAttribute(key,value);
  parent.append(e);
  return e;
}
const xy=p=>[-p[1],p[0]];
function drawCourt(){
  const group=$('routes');
  group.replaceChildren();
  $('chartTitle').textContent=motion?'Player recovery':'Shot placement';
  $('placement').setAttribute('aria-pressed',String(!motion));
  $('recovery').setAttribute('aria-pressed',String(motion));
  $('map').setAttribute('viewBox',motion?'-20.5 -9 33 18':'-18 -8.7 36 17.4');
  $('labels').firstElementChild.textContent=motion?'HITTER AT CONTACT →':'HITTER →';
  const indices=filtered.map((s,i)=>i).filter(i=>motion?filtered[i].recovery:filtered[i].landing);
  indices.sort((a,b)=>Number(a===selected)-Number(b===selected));
  for(const i of indices){
    const shot=filtered[i],active=i===selected;
    const points=(motion?shot.recovery.path:[shot.origin,shot.landing]).map(xy);
    const color=active?'#e8ff68':'#65d8ff';
    const name=shot.title+' · Shot '+shot.number+' · '+shot.kind;
    const g=svg(group,'g',{class:'route',role:'button',tabindex:'0','aria-label':name,'aria-pressed':active});
    const poly=points.map(p=>p.join(',')).join(' ');
    svg(g,'title',{}).textContent=name;
    svg(g,'polyline',{points:poly,fill:'none',stroke:'transparent','stroke-width':.75});
    svg(g,'polyline',{points:poly,fill:'none',stroke:color,'stroke-width':active ? .14 : .09,
      opacity:active?1:.6,'stroke-linecap':'round','stroke-linejoin':'round'});
    const [x0,y0]=points[0],[x1,y1]=points.at(-1);
    svg(g,'circle',{cx:x0,cy:y0,r:active ? .25 : .17,fill:'#16416d',stroke:color,'stroke-width':.10});
    if(active)svg(g,'circle',{cx:x1,cy:y1,r:.64,fill:color,opacity:.22});
    svg(g,'circle',{cx:x1,cy:y1,r:active ? .34 : .24,fill:color,stroke:'#092847','stroke-width':.065});
    g.onclick=()=>inspect(i);
    g.onkeydown=e=>{
      if(e.key==='Enter'||e.key===' '){
        e.preventDefault();inspect(i);group.lastChild.focus();
      }
    };
  }
  $('available').textContent=indices.length+' of '+filtered.length+(motion?' tracked':' mapped');
  $('notice').hidden=indices.includes(selected);
  $('notice').textContent=filtered[selected].checkFit?'Court fit needs review':
    motion?'No continuous track to the next reply':'No paired placement for this contact';
}
function link(shot,frame){
  const root='../'.repeat(shot.clip.split('/').length-1);
  const state=new URLSearchParams({player:player.value,rally:rally.value,kind:kind.value,selected,motion});
  const qs=new URLSearchParams({frame,from:'players',index:root+'Players.html',state});
  return shot.clip+'?'+qs;
}
function inspect(index){
  selected=index;
  const shot=filtered[index],r=shot.recovery;
  $('position').textContent=(index+1)+' / '+filtered.length;
  $('prev').disabled=$('next').disabled=filtered.length===1;
  $('shotId').textContent=shot.title+' · Shot '+shot.number;
  $('description').textContent=shot.kind;
  $('match').textContent='vs '+shot.opponent+' · Frame '+(shot.frame+1);
  const photo=photos[shot.clip]?.[shot.frame];
  $('image').hidden=!photo;
  if(photo){
    $('image').src='data:image/jpeg;base64,'+photo;
    $('image').alt=player.value+' at estimated contact, '+shot.title;
  }else $('image').removeAttribute('src');
  const notes=[];
  if(shot.checkFit)notes.push('Weak court fit. Placement and movement estimates withheld.');
  else{
    if(shot.landing){
      const depth=11.885-Math.abs(shot.landing[1]);
      notes.push(shot.direction+' · '+metric(Math.abs(depth))+(depth<0?' beyond':' inside')+' the baseline.');
    }else notes.push('Placement unavailable.');
    if(r)notes.push('Distance from center changed from '+metric(Math.abs(r.start[0]))+' to '+metric(Math.abs(r.end[0]))+' in '+(r.elapsedMs/1000).toFixed(2)+' s.');
    else notes.push('No continuous track to an opponent reply.');
  }
  $('outcome').textContent=notes.join(' ');
  $('open').href=link(shot,shot.frame);
  $('reply').hidden=!r;
  if(r)$('reply').href=link(shot,r.replyFrame);
  drawCourt();
}
function comparison(shots){
  $('rows').replaceChildren();
  for(const key of distinct(shots.map(s=>s.clip))){
    const rows=shots.filter(s=>s.clip===key),first=rows[0],summary=stats(rows);
    const tr=$('rows').insertRow();
    tr.classList.toggle('selected',rally.value===key);
    const button=document.createElement('button');
    button.textContent=first.title;
    button.onclick=()=>{
      rally.value=rally.value===key?'':key;
      refresh();
      $('scope').scrollIntoView({block:'center'});
    };
    tr.insertCell().append(button);
    if(first.checkFit){
      const flag=document.createElement('span');
      flag.className='tag';flag.textContent='Check fit';button.after(flag);
    }
    for(const text of [first.opponent,rows.length,summary.cross,summary.replies,summary.offset,summary.delta]){
      tr.insertCell().textContent=text;
    }
  }
}
function refresh(){
  const all=profiles[player.value];
  const shots=all.filter(s=>!kind.value||kind.value===s.kind);
  const titles=new Map(shots.map(s=>[s.clip,s.title]));
  const previous=rally.value;
  rally.replaceChildren(new Option('All rallies',''));
  for(const [key,title] of titles)rally.add(new Option(title,key,false,key===previous));
  filtered=shots.filter(s=>!rally.value||rally.value===s.clip);
  const summary=stats(filtered);
  const count=distinct(filtered.map(s=>s.clip)).length;
  $('scope').textContent=count+(count===1?' rally':' rallies')+'  ·  '+filtered.length+' estimated '+(filtered.length===1?'contact':'contacts');
  $('zones').textContent=summary.split;
  $('cross').textContent=summary.cross;
  $('offset').textContent=summary.offset;
  $('delta').textContent=summary.delta;
  $('windows').textContent='Median over '+summary.replies+' '+(summary.replies===1?'reply':'replies');
  $('caution').textContent='This sample covers '+(count===1?'one short rally':count+' short rallies')+'. These estimates describe the selected footage. Longer match histories are needed to assess tendencies, fatigue or performance under pressure.';
  comparison(shots);
  const available=filtered.findIndex(s=>motion?s.recovery:s.landing);
  inspect(Math.max(0,available));
}
function changePlayer(){
  $('measure').textContent=player.value;
  rally.replaceChildren();
  kind.replaceChildren(new Option('All strokes',''));
  for(const stroke of distinct(profiles[player.value].map(s=>s.kind)))kind.add(new Option(stroke,stroke));
  refresh();
}
function switchMode(next){
  motion=next;
  const available=filtered.findIndex(s=>motion?s.recovery:s.landing);
  const current=filtered[selected];
  if((motion?current.recovery:current.landing)||available===-1)drawCourt();
  else inspect(available);
}
for(const name of Object.keys(profiles))player.add(new Option(name,name));
player.onchange=changePlayer;
rally.onchange=kind.onchange=refresh;
$('placement').onclick=()=>switchMode(false);
$('recovery').onclick=()=>switchMode(true);
$('prev').onclick=()=>inspect((selected-1+filtered.length)%filtered.length);
$('next').onclick=()=>inspect((selected+1)%filtered.length);
$('export').onclick=()=>{
  const text=JSON.stringify({player:player.value,perspective:'hitter at near end, x positive toward hitter’s right',shots:filtered},null,2);
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
  a.download='CourtEdge-'+player.value.replaceAll(' ','-')+'.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
const state=new URLSearchParams(location.hash.slice(1));
function restore(select,value){
  if([...select.options].some(o=>o.value===value))select.value=value;
}
restore(player,state.get('player'));
motion=state.get('motion')==='true';
changePlayer();
if(state.has('player')){
  restore(kind,state.get('kind'));
  restore(rally,state.get('rally'));
  refresh();
  const index=Number(state.get('selected'));
  if(Number.isInteger(index)&&filtered[index])inspect(index);
}
