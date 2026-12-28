'use strict';
const $=id=>document.getElementById(id);
const {frames,shots,fps,meta,width,height}=data;
const shortName=name=>name.endsWith(' player')?name:name.split(' ').pop();
const people=[meta.far,meta.near],colors=['#ffa063','#46f6d7'],last=frames.length-1;
const video=$('video'),canvas=$('overlay'),ctx=canvas.getContext('2d');
const icons={
  court:'<path d="M5 4h14l3 16H2zM12 7v10M4 12h16M8 4L6 20M16 4l2 16M8 7h8M7 17h10"/>',
  play:'<path d="M6 4v16l14-8z" fill="currentColor"/>',pause:'<path d="M8 5v14M16 5v14" stroke-width="4"/>',
  prev:'<path d="M5 5v14M19 5L8 12l11 7z"/>',next:'<path d="M19 5v14M5 5l11 7-11 7z"/>',
  full:'<path d="M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5"/>',close:'<path d="M6 6l12 12M6 18L18 6"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 16v-5m0-4v.25"/>',
  down:'<path d="M4 16v4h16v-4M12 3v12M7 10l5 5 5-5"/>',
  ball:'<circle cx="16" cy="9" r="5"/><path d="M8 8l-5 5m7-1-6 6m10-3-5 5"/>',
  pose:'<circle cx="12" cy="5" r="2"/><path d="M4 8l8 3 8-3m-8 3v4m-5 6 5-6 5 6"/>',
  path:'<path d="M6 17c0-7 12 0 12-10M4 17a2 2 0 104 0 2 2 0 10-4 0M16 6a2 2 0 104 0 2 2 0 10-4 0"/>'
};
const icon=k=>'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+icons[k]+'</svg>';
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
function el(tag,css,txt){
  const element=document.createElement(tag);
  if(css)element.className=css;
  if(txt)element.textContent=txt;
  return element;
}
function dot(side){
  const mark=el('span','dot');
  mark.style.setProperty('--col',colors[side]);
  return mark;
}
function svg(parent,tag,attrs,txt=''){
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,v));
  node.textContent=txt;
  parent.append(node);
  return node;
}
function format(t){
  const cs=Math.round(100*t);
  return Math.floor(cs/6000)+':'+(Math.floor(cs/100)%60).toString().padStart(2,'0')+'.'+String(cs%100).padStart(2,'0');
}
function landing(s){
  if(!s.landing)return 'Landing unresolved';
  if(data.calibration.checkFit)return 'Check court fit';
  const [x,y]=s.landing,depth=11.885-Math.abs(y);
  const target=Math.abs(x)<=1.37?'Center':(x<0?'Left':'Right');
  return target+' · '+Math.abs(depth).toFixed(1)+' m '+(depth<0?'long':'from baseline');
}
$('players').append(people[1],el('span','',' vs '),people[0]);
$('event').innerHTML='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M4 5h16l2 14H2zM12 5v14M3 12h18M8 5L7 19M16 5l1 14"/></svg>';
$('event').append(meta.title,el('b'),meta.stage);
const observations=frames.filter(f=>f.ball?.[2]==='observed').length;
const interpolated=frames.filter(f=>f.ball?.[2]==='interpolated').length;
$('summary').textContent=frames.length+' frames at '+fps.toFixed(2)+' fps. The tracker selected a ball detection in '+observations+' frames and interpolated '+interpolated+'. Coverage alone does not establish accuracy.';
const fit=data.calibration;
const fitSummary=fit.method==='manual'?'The court uses supplied corner positions.':
  'Court line detection matched '+Math.round(100*fit.support)+'% of sampled locations in the median image. The weakest sampled frame matched '+Math.round(100*fit.minFrameSupport)+'%. These rates measure paint overlap. They cannot establish accuracy in meters.';
$('calibration').append(el('strong','','Court fit. '),fitSummary+' Toggle Court lines to compare the projection with the footage.');
$('fit').textContent=fit.checkFit?'Check fit':fit.method==='manual'?'Manual fit':'Auto fit';
$('fit').title='Toggle court lines. '+fitSummary;
$('fit').classList.toggle('warn',fit.checkFit);
$('fit').onclick=()=>$('lines').click();
$('fitWarning').hidden=!fit.checkFit;
$('foot').append(shots.length+' likely contacts · '+data.bounces.length+' bounce candidates · '+shots.filter(s=>s.landing).length+' linked to shots. ');
if(meta.source){
  let link=el('span','',meta.source);
  if(/^https:\/\//.test(meta.source_url)){
    link=el('a','',meta.source);link.href=meta.source_url;link.target='_blank';link.rel='noopener noreferrer';
  }
  $('foot').append(link);
}
const paths=[],pins=[];
const pathstrings=[[],[]];
people.forEach((name,side)=>{
  const path=frames.map((f,i)=>{
    const p=f.players[side]?.ground;
    return p?((i&&frames[i-1].players[side]?.ground?'L':'M')+(p[0]*11).toFixed(2)+','+(p[1]*11).toFixed(2)):'';
  });
  const col=colors[side];
  pathstrings[side]=path;
  const lines=svg($('motion'),'g',{fill:'none',stroke:col,'stroke-linecap':'round','stroke-linejoin':'round'});
  svg(lines,'path',{d:path.join(' '),'stroke-opacity':.48,'stroke-width':2.6});
  paths.push(svg(lines,'path',{'stroke-width':2.8}));
  const pin=svg($('map'),'g',{});
  svg(pin,'circle',{r:10,fill:col,opacity:.22});
  svg(pin,'circle',{r:5.7,fill:col,stroke:'#fff','stroke-width':1.5});
  pins.push(pin);
  const end=frames.findLast(f=>f.players[side]?.ground)?.players[side]?.ground;
  const label=frames.some(f=>!f.players[side])?' *':'';
  const count=el('b','',end?end[2].toFixed(1)+' m':'—');
  const box=$(side?'near':'far');
  box.append(dot(side),shortName(name)+label,count);
  box.title=name;
});
const cards=shots.map((shot,k)=>{
  const card=el('button','shot'),photo=el('div','photo'),image=el('img');
  image.src='data:image/jpeg;base64,'+crops[k]; image.alt='';
  photo.append(image,el('span','','Shot '+(k+1)),el('time','',format(shot.frame/fps)));
  const label=el('div','identity');
  label.append(dot(shot.side),shortName(people[shot.side]),el('span','kind',shot.kind));
  const target=el('div','target',landing(shot));
  if(shot.direction)target.prepend(el('span','',shot.direction));
  card.append(photo,label,target);
  card.title=shot.cue;
  card.onclick=()=>jump(shot.frame);
  $('shots').append(card);
  const mark=el('div','marker');
  mark.style.left=(100*shot.frame/last)+'%';mark.style.background=colors[shot.side];
  $('timeline').append(mark);
  if(shot.landing){
    const pin=svg($('dots'),'g',{transform:'translate('+shot.landing.map(v=>v*11).join(' ')+')'});
    svg(pin,'circle',{r:7.8,fill:colors[shot.side],stroke:'#173364','stroke-width':1.1});
    svg(pin,'text',{'text-anchor':'middle',y:3.4,fill:'#061933'},k+1);
    svg(pin,'title',{},'Shot '+(k+1)+' · '+landing(shot));
  }
  return card;
});
for(const bounce of data.bounces){
  if(shots.some(s=>s.bounce===bounce.frame))continue;
  const [x,y]=bounce.landing;
  const ring=svg($('dots'),'circle',{cx:x*11,cy:y*11,r:5,stroke:'#fff','stroke-width':1.6,fill:'none'});
  svg(ring,'title',{},'Unpaired bounce · Frame '+(bounce.frame+1));
}
if(!cards.length)$('seq').querySelector('p').textContent='No contacts detected';
const mapped=data.placements.filter(p=>p.mapped);
if(mapped.length){
  $('patterns').append(el('strong','','Crosscourt estimates  ·  '),mapped.map(p=>
    shortName(people[p.side])+' '+p.crosscourt+' of '+p.mapped+' mapped shots').join('   /   '));
}
let active=-1,preview=-1;
function inspect(index){
  if(active===index)return;
  active=index;
  const s=shots[index];
  if(!s)return;
  cards.forEach((card,j)=>card.setAttribute('aria-current',String(j===index)));
  $('detail').hidden=false;
  $('stroke').textContent='Shot '+(index+1)+' · '+shortName(people[s.side])+' · '+s.kind;
  $('cue').textContent=s.cue;
  $('pace').textContent=s.groundKmhRange?s.groundKmhRange.join('–')+' km/h':'Pace unavailable';
  $('timing').textContent=s.groundKmhRange?'Experimental horizontal average · '+s.flightMs+' ms':
    fit.checkFit?'Check court fit':s.bounce==null?'No paired bounce':'Insufficient tracking evidence';
  $('prep').onclick=()=>jump(s.frame-Math.round(.25*fps),index);
  $('hit').onclick=()=>jump(s.frame);
  $('bounce').disabled=s.bounce==null;
  $('bounce').onclick=()=>jump(s.bounce);
  const route=$('chord');
  route.replaceChildren();
  if(s.origin&&s.landing){
    const [x1,y1]=s.origin.map(n=>n*11),[x2,y2]=s.landing.map(n=>n*11);
    svg(route,'line',{x1,y1,x2,y2,stroke:'#fff','stroke-width':1.6,'stroke-dasharray':'4 4'});
    svg(route,'circle',{cx:x1,cy:y1,r:3.3,fill:'#fff'});
    svg(route,'title',{},'Estimated contact to bounce · Shot '+(index+1));
  }
}
canvas.width=width;canvas.height=height;
const enabled=key=>$(key).getAttribute('aria-pressed')==='true';
const bones=[[5,6],[5,7],[7,9],[6,8],[8,10],[5,11],[6,12],[11,12],[11,13],[13,15],[12,14],[14,16]];
const unit=width/1920;
function segment(p,q,color,w,dashed=false){
  ctx.beginPath();ctx.setLineDash(dashed?[7*unit,7*unit]:[]);ctx.moveTo(p[0],p[1]);ctx.lineTo(q[0],q[1]);
  ctx.strokeStyle=color;ctx.lineWidth=w*unit;ctx.stroke();
}
function circle(p,r,color,fill=false,dashed=false){
  ctx.beginPath();ctx.setLineDash(dashed?[8*unit,6*unit]:[]);ctx.arc(p[0],p[1],r*unit,0,Math.PI*2);
  if(fill){ctx.fillStyle=color;ctx.fill()}else{ctx.strokeStyle=color;ctx.lineWidth=3.7*unit;ctx.stroke()}
}
function draw(i){
  ctx.clearRect(0,0,width,height);ctx.lineCap='round';
  const row=frames[i];
  if(enabled('lines'))for(const [a,b] of fit.lines){
    segment(a,b,'#09162d80',6);
    segment(a,b,'#39fff0',3.5);
  }
  $('motion').style.visibility=enabled('paths')?'visible':'hidden';
  row.players.forEach((p,k)=>{
    const g=p?.ground;
    pins[k].style.visibility=g?'visible':'hidden';
    if(g)pins[k].setAttribute('transform','translate('+g[0]*11+' '+g[1]*11+')');
    paths[k].setAttribute('d',pathstrings[k].slice(0,i+1).join(' '));
    if(!p||!enabled('pose'))return;
    const visible=j=>p.pose[j][2]>=.35;
    for(const [a,b] of bones)if(visible(a)&&visible(b)){
      segment(p.pose[a],p.pose[b],'#09162d80',6.5);
      segment(p.pose[a],p.pose[b],colors[k],3.7);
    }
    for(let j=5;j<17;j++)if(visible(j))circle(p.pose[j],3.8,'#fff',true);
  });
  $('alert').textContent='';
  if(!enabled('ball'))return;
  const tail=Math.round(.45*fps);
  for(let f=Math.max(i-tail+1,1);f<=i;f++){
    const a=frames[f-1].ball,b=frames[f].ball;
    if(!a||!b)continue;
    ctx.globalAlpha=Math.max(.12,1-(i-f)/tail);
    const gap=a[2]!=='observed'||b[2]!=='observed';
    segment(a,b,'#efff60',4.4,gap);
  }
  ctx.globalAlpha=1;
  if(row.ball){
    const gap=row.ball[2]!=='observed';
    circle(row.ball,19,gap?'#fff':'#efff60',false,gap);
    if(gap)$('alert').textContent='Ball position estimated';
  } else $('alert').textContent='Ball not tracked';
}
const check=data.validation;
const ratio=(a,b)=>a+' / '+b;
if(check){
  const clips=$('clips');
  for(const [key,title] of check.clips){
    clips.add(new Option(title,key,false,check.key===key));
  }
  clips.onchange=()=>{location.href='../'+clips.value+'/CourtEdge.html'};
  for(const id of ['clips','reference','review','scoring','comparison'])$(id).hidden=false;
  $('qualityTitle').textContent=check.role+' · within '+check.radius+' px';
  $('quality').textContent=ratio(check.correct,check.visible)+'  ('+(100*check.correct/check.visible).toFixed(1)+'%)';
  $('median').textContent=check.medianPx===null?'—':check.medianPx.toFixed(1)+' px';
  $('matches').textContent=ratio(check.contacts.correct,check.contacts.labeled);
  $('landings').textContent=ratio(check.bounces.correct,check.bounces.labeled);
  $('scoring').textContent='The pink cross is the TrackNet label. The score counts visible frames, including misses. Median error uses frames with a location from both sources. A hit or bounce must be within '+check.tolerance+' frames of the annotation. Each event can match only once. An asterisk indicates missing player detections.';
  $('comparison').textContent=check.directCorrect+' direct matches and '+(check.correct-check.directCorrect)+' interpolated. The pink cross shows the reference. '+(check.role==='Holdout'?'This rally was held out for testing.':'This rally helped tune the tracker.');
  // The event totals also act as shortcuts to missed annotated contacts and bounces.
  function reviewAt(indices){
    $('reference').setAttribute('aria-pressed','true');
    $('ball').setAttribute('aria-pressed','true');
    jump(indices.find(i=>i>current)??indices[0]);
  }
  $('miss').disabled=!check.review.length;
  $('miss').onclick=()=>reviewAt(check.review);
  for(const [id,event,name] of [['matches',check.contacts,'contact'],['landings',check.bounces,'bounce']]){
    if(event.extra.length){
      const extra=el('button','reviewEvent',event.extra.length+' extra '+name+(event.extra.length===1?'':'s')+' ↗');
      extra.style.display='inline-flex';
      extra.onclick=()=>reviewAt(event.extra);
      $('comparison').append(' ',extra);
    }
    const missed=event.missedIntervals.map(interval=>interval[0]);
    if(!missed.length)continue;
    const link=el('button','reviewEvent',$(id).textContent+'  ↗');
    link.title='Next missed '+name;
    link.setAttribute('aria-label',link.title);
    link.onclick=()=>reviewAt(missed);
    $(id).replaceChildren(link);
  }
  if(check.contacts.missedIntervals.length||check.bounces.missedIntervals.length)
    $('comparison').append(' Select a blue total to inspect a missed event.');
  $('reference').onclick=()=>{
    $('reference').setAttribute('aria-pressed',String(!enabled('reference')));
    sync(current);
  };
}
function compareFrame(i){
  if(!check)return;
  const {visibility,xy}=check.labels[i],ball=frames[i].ball;
  const field=$('errorNow');
  if(visibility===0||visibility===3){
    field.textContent=visibility===3?'Obscured':'Out of view';
    field.dataset.error=String(Boolean(ball));
    return;
  }
  const error=ball?Math.hypot(xy[0]-ball[0],xy[1]-ball[1]):Infinity;
  field.textContent=ball?error.toFixed(1)+' px':'No detection';
  field.dataset.error=String(error>check.radius);
  if(!enabled('reference'))return;
  const [x,y]=xy;
  for(const [color,w] of [['#30132e',6],['#ff85ca',3]]){
    segment([x-7,y],[x+7,y],color,w);
    segment([x,y-7],[x,y+7],color,w);
  }
}
let current=0;
let requestedFrame=null,seekQueued=false;
$('seek').max=last;
$('time').textContent='/ '+format(frames.length/fps);
function sync(i){
  current=Math.max(0,Math.min(last,i));draw(current);compareFrame(current);
  $('frame').textContent='Frame '+(current+1)+' / '+frames.length;
  $('stamp').textContent=format(current/fps);
  $('seek').value=current;
  const stop=(current/last*100)+'%';
  $('seek').style.background='linear-gradient(to right,#cdddff '+stop+',#486281 '+stop+')';
  $('prev').disabled=current===0;$('next').disabled=current===last;
  if(preview>=0&&current>=shots[preview].frame)preview=-1;
  if(shots.length)inspect(preview>=0?preview:Math.max(0,shots.findLastIndex(s=>s.frame<=current)));
}
function jump(i,preparing=-1){
  video.pause();
  preview=preparing;
  i=Math.max(0,Math.min(last,i));
  // The decoder can lag the slider, especially if several seeks arrive together.
  // Hide the tracking canvas until the video confirms the requested frame.
  canvas.hidden=true;
  requestedFrame=i;
  sync(i);
  if(!seekQueued){
    seekQueued=true;
    queueMicrotask(()=>{seekQueued=false;seekVideo()});
  }
}
function seekVideo(){
  if(video.seeking||!video.readyState||requestedFrame===null)return;
  if(Math.floor(video.currentTime*fps)===requestedFrame&&video.readyState>=2){
    requestedFrame=null;
    canvas.hidden=false;
    return;
  }
  video.currentTime=(requestedFrame+.12)/fps;
}
video.addEventListener('loadedmetadata',seekVideo);
video.addEventListener('seeked',seekVideo);
video.addEventListener('loadeddata',seekVideo);
video.addEventListener('error',()=>{$('alert').textContent='Video unavailable. Check MP4 support.'});
function start(){
  if(!video.paused){video.pause();return}
  if(current>=last)jump(0);
  video.play().catch(()=>{$('alert').textContent='Playback unavailable. Open in Chrome or Safari.'});
}
let loop=0;
function follow(epoch){
  if(epoch!==loop||video.paused)return;
  if(video.requestVideoFrameCallback){
    video.requestVideoFrameCallback((now,metadata)=>{
      if(epoch!==loop||video.paused)return;
      if(requestedFrame===null)sync(Math.round(metadata.mediaTime*fps));
      follow(epoch);
    });
  }else{
    if(requestedFrame===null)sync(Math.floor(video.currentTime*fps));
    requestAnimationFrame(()=>follow(epoch));
  }
}
video.addEventListener('play',()=>{
  $('play').innerHTML=icon('pause');$('play').setAttribute('aria-label','Pause');follow(++loop);
});
video.addEventListener('pause',()=>{
  ++loop;
  $('play').innerHTML=icon('play');$('play').setAttribute('aria-label','Play');
});
video.addEventListener('ended',()=>sync(last));
video.playbackRate=.5;
$('rate').onchange=()=>video.playbackRate=Number($('rate').value);
$('seek').oninput=e=>jump(Number(e.target.value));
$('play').onclick=$('film').onclick=start;
$('prev').onclick=()=>jump(current-1);
$('next').onclick=()=>jump(current+1);
$('expand').onclick=()=>{
  if(document.fullscreenElement)document.exitFullscreen();
  else $('monitor').requestFullscreen();
};
if(!document.fullscreenEnabled)$('expand').style.display='none';
for(const id of ['paths','pose','ball','lines'])$(id).onclick=()=>{$(id).setAttribute('aria-pressed',String(!enabled(id)));sync(current)};
$('how').onclick=()=>{video.pause();$('notes').showModal()};
$('close').onclick=()=>$('notes').close();
$('export').onclick=()=>{
  const a=el('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
  a.download='CourtEdge.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
};
document.addEventListener('keydown',e=>{
  if($('notes').open||e.target.tagName==='SELECT'||e.metaKey||e.altKey||e.ctrlKey)return;
  if(e.code==='Space'&&e.target.tagName!=='BUTTON'){e.preventDefault();start()}
  if(e.code==='ArrowRight'||e.code==='ArrowLeft'){e.preventDefault();jump(current+(e.code==='ArrowRight'?1:-1))}
});
const entry=new URLSearchParams(location.search);
const entryFrame=Number(entry.get('frame'));
sync(0);
if(Number.isInteger(entryFrame)&&entryFrame>0&&entryFrame<=last)jump(entryFrame);
if(entry.get('from')==='players'){
  const back=el('a','utility','← Player analysis');
  const index=entry.get('index')?.match(/^(?:\.\.\/)*Players\.html$/)?.[0]||'Players.html';
  back.href=index+'#'+new URLSearchParams(entry.get('state')||'');
  back.style.color='#2459d9';
  back.style.textDecoration='none';
  back.style.paddingLeft='0';
  back.style.width='fit-content';
  $('players').parentElement.before(back);
  back.style.marginTop='12px';
  $('players').parentElement.style.marginTop='4px';
}
