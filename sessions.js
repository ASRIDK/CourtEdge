// All time joins are calculated during the local export. Playback never fetches a quote.
(()=>{
  const sessions=db.sessions,video=$('sessionVideo'),step=$('sessionStep'),picker=$('sessionPick');
  if(!sessions.length){
    $('sessionBody').hidden=picker.disabled=$('sessionExport').disabled=true;
    text('sessionScope','No recordings yet. Run python3 courtside.py --demo and rebuild the dashboard.');
    return;
  }
  const time=ms=>new Date(ms).toISOString().slice(11,23)+' UTC';
  const elapsed=ms=>(ms/1000).toFixed(2)+'s';
  const ms=v=>count(v)+' ms';
  const valid=r=>r.status==='Ready';
  let s,index=0,cursor,demo=false;
  for(const item of sessions){
    const name=item.mode==='demo'?'Test reel · Synthetic prices':item.title;
    picker.add(new Option(stamp(item.startMs).slice(11,19)+' · '+name,item.id));
  }
  function plot(){
    const svg=$('sessionPlot');
    svg.replaceChildren();
    const add=(name,attrs,label)=>{
      const e=document.createElementNS(svg.namespaceURI,name);
      for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
      if(label!=null)e.textContent=label;
      svg.append(e);return e;
    };
    const bids=s.rows.flatMap(r=>r.quotes.slice(0,2).map(q=>q?.bid)).filter(Number.isFinite);
    const lo=bids.length?Math.max(0,Math.min(...bids)-.01):0;
    const hi=bids.length?Math.min(1,Math.max(...bids)+.01):1;
    const x=i=>64+542*i/Math.max(1,s.rows.length-1);
    const y=n=>24+188*(hi-n)/(hi-lo);
    for(let i=0;i<5;i++){
      const v=hi-(hi-lo)*i/4;
      add('line',{x1:64,x2:606,y1:y(v),y2:y(v),stroke:'#355276'});
      add('text',{x:55,y:y(v)+4,'text-anchor':'end'},price(v));
    }
    for(const [k,color] of [[0,'#e8ff68'],[1,'#6acbff']]){
      let prev=null;
      for(const [i,row] of s.rows.entries()){
        const n=row.quotes[k]?.bid;
        if(n==null){prev=null;continue;}
        if(prev!=null&&valid(row)){
          add('line',{x1:x(i-1),y1:y(prev),x2:x(i),y2:y(n),stroke:color,'stroke-width':2.5});
        }
        add('circle',{cx:x(i),cy:y(n),r:k?2.6:4,fill:color,opacity:valid(row)?1:.38});
        prev=valid(row)?n:null;
      }
    }
    add('text',{x:64,y:240},time(s.rows[0].knownMs).slice(0,8));
    add('text',{x:606,y:240,'text-anchor':'end'},time(s.rows.at(-1).knownMs).slice(0,8));
    cursor=add('line',{y1:10,y2:224,stroke:'white','stroke-dasharray':'4 4'});
    svg.onclick=e=>{
      const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
      show(Math.round((p.x-64)*(s.rows.length-1)/542));
    };
  }
  function show(i,seek=true){
    index=Math.max(0,Math.min(s.rows.length-1,i));
    const r=s.rows[index],m=r.motion,w=r.wire;
    step.value=index;
    $('sessionPrev').disabled=index===0;
    $('sessionNext').disabled=index===s.rows.length-1;
    text('sessionPosition','Snapshot '+(index+1)+' / '+s.rows.length);
    text('sessionTime',time(r.startMs)+' · +'+elapsed(r.startMs-s.startMs));
    text('sessionState',valid(r)?'Quotes checked':r.status);
    const strip=$('sessionStrip');
    strip.querySelector('.selected')?.classList.remove('selected');
    strip.children[index].classList.add('selected');
    for(const button of $('sessionPoints').children){
      button.setAttribute('aria-pressed',String(+button.dataset.ms===w?.receivedMs));
    }
    if(s.video){
      text('sessionMotion',m?m.state:'Motion unavailable');
      if(seek){
        video.pause();
        const frame=r.frame??0;
        video.currentTime=(frame+.25)/s.fps;
      }
    }else{
      text('sessionMotion','');
      const x=64+542*index/Math.max(1,s.rows.length-1);
      for(const key of ['x1','x2'])cursor.setAttribute(key,x);
    }
    const body=$('sessionQuotes');body.replaceChildren();
    for(const [k,q] of r.quotes.entries()){
      const tr=body.insertRow(),side=tr.insertCell();
      side.textContent=demo?'Test '+(k+1):k?'Polymarket':'Kalshi';
      tag(side,'small',s.names[k===2?1:0]);
      for(const field of ['bid','ask']){
        const cell=tr.insertCell();cell.textContent=price(q?.[field]);
        if(q?.[field+'Size']!=null)tag(cell,'small',count(q[field+'Size']));
      }
      const age=tr.insertCell();
      age.textContent=demo||!q||q.source==null?'—':ms(r.knownMs-q.source);
      if(q&&!demo)tag(age,'small',ms(r.knownMs-q.received)+' local');
    }
    text('sessionAge',demo?'Prices and sizes are generated for this timing test.':
      'Size appears below each price. Age uses the source timestamp where available. Local age starts at receipt.');
    if(demo){
      text('sessionSource','Motion sample');
      text('sessionScore',m?'Frame '+(m.frame+1)+' · '+m.state:'No usable sample');
      text('sessionScoreDetail',m?'Far '+m.far+' px/s · Near '+m.near+' px/s. Processed in '+ms(m.processedMs-m.receivedMs)+'.':
        'The detector needs three consecutive intervals with reliable court geometry.');
    }else{
      text('sessionSource',w?'Score stream · '+w.state:'Event snapshot · '+r.state);
      text('sessionScore',w?[w.period,w.score].filter(Boolean).join(' · ')||'Score unavailable':
        s.scoreEvents?'No recent point update':[r.period,r.score].filter(Boolean).join(' · ')||'Score unavailable');
      const details=[];
      if(w){
        if(w.points.every(v=>v!=null))details.push('Points '+w.points.join('–'));
        if(w.serving)details.push(w.serving+' side serving');
        details.push('received '+ms(r.startMs-w.receivedMs)+' before the poll');
      }else if(s.scoreEvents)details.push('No stream update in the prior 10 seconds. Event snapshot '+(r.score||'unavailable'));
      else details.push('The score snapshot may lag play. No point stream recorded');
      let note=details.join(' · ')+'.';
      if(r.scoreMismatch)note+=' The event snapshot differs ('+r.score+'). Video link blocked.';
      if(Number.isFinite(Date.parse(r.eventUpdatedAt)))note+=' Event updated '+time(Date.parse(r.eventUpdatedAt))+'.';
      text('sessionScoreDetail',note);
    }
    text('sessionCheckTitle',demo?'Frame timing':'Capture timing');
    text('sessionCheck',demo?(m?'Frame received '+time(m.receivedMs)+'. Motion was available '+ms(r.startMs-m.availableMs)+' before this snapshot.':'No reliable reading was available at this instant.'):
      'Collected in '+ms(r.knownMs-r.startMs)+'. '+(r.linked?'Video and score available before the request.':'No verified combination of video, live score and books.')+' '+s.terms+'.');
    text('sessionOutcome',demo?'Scope':'Later Kalshi bid');
    text('sessionLater',demo?'This reel contains three archived rallies, cutaways and a repeat. These test prices never enter the paper replay.':
      r.laterBid==null?'No continuous sequence of checked quotes to a request 5–7 seconds later.':
      price(r.laterBid)+' for '+count(r.laterSize)+' displayed contracts after '+elapsed(r.laterMs-r.knownMs)+'. A displayed price cannot establish a fill.');
  }
  function loadSession(){
    s=sessions.find(v=>v.id===picker.value);
    demo=s.mode==='demo';
    const n=s.rows.length,good=s.rows.filter(valid).length;
    text('sessionScope',s.title+' · '+stamp(s.startMs));
    text('sessionNote',demo?'Synthetic prices and local video only. Use the slider to inspect the last motion sample available before each snapshot.':
      (s.video?'Recording available. ':'No video linked to this fixture. ')+(s.videoError?s.videoError+'. ':'')+
      'Recorded public data only. Clock warnings and incomplete books are excluded from later price checks.');
    stats('sessionStats',demo?[
      ['Video frames',count(s.frames),s.fps+' fps · test reel'],
      ['Test snapshots',n,'Every '+ms(s.intervalMs)],
      ['Usable motion',s.withMotion+' / '+n,'Before the snapshot'],
      ['Market links',0,'Test data stays separate']
    ]:[
      ['Recorded snapshots',n,'Every '+s.intervalMs/1000+' seconds'],
      ['Checked quotes',good+' / '+n,'Timing and book checks'],
      ['Score updates',s.scoreEvents,'Sports stream messages'],
      ['Video links',s.linked,'Verified combinations']
    ]);
    step.max=n-1;
    video.pause();video.onloadedmetadata=null;
    video.hidden=!s.video;$('sessionPlot').toggleAttribute('hidden',!!s.video);
    text('sessionTitle',s.video?'Court camera':s.names[0]+' · Recorded bids');
    text('sessionBookTitle',demo?'Simulated books':'Order books');
    text('sessionLegend',s.video?'Lime · Active     /     Blue · Quiet     /     Gray · Unavailable':
      'Lime · Kalshi     /     Blue · Polymarket     /     Faded · Excluded');
    text('sessionFine',demo?'Times refer to playback of the local test reel. Each snapshot uses only samples processed by its start.':
      'The chart follows snapshot order. The strip marks checked quotes in blue and excluded quotes in gray. All times are UTC. A score update can arrive late. The feed’s home and away labels are preserved.');
    const strip=$('sessionStrip');strip.replaceChildren();
    for(const r of s.rows)tag(strip,'span',null,s.video?(r.motion?.state.toLowerCase()||''):valid(r)?'quiet':'');
    const buttons=$('sessionPoints');buttons.replaceChildren();
    const seen=new Set();
    for(const [i,r] of s.rows.entries()){
      const w=r.wire;
      if(!w||seen.has(w.receivedMs))continue;
      seen.add(w.receivedMs);
      const label=w.points.every(v=>v!=null)?w.points.join('–'):w.score||w.period||'Update';
      const b=tag(buttons,'button',label);
      tag(b,'small',time(w.receivedMs).slice(0,8));
      b.dataset.ms=w.receivedMs;
      b.onclick=()=>show(i);
    }
    $('sessionJumps').hidden=!buttons.childElementCount;
    strip.onclick=e=>{
      const box=strip.getBoundingClientRect();show(Math.floor((e.clientX-box.left)*n/box.width));
    };
    if(s.video){
      video.src=s.video;
      video.onloadedmetadata=()=>show(index);
    }else{
      video.removeAttribute('src');video.load();plot();
    }
    const focus=s.rows.findIndex(r=>s.video?r.motion:valid(r)&&r.wire);
    show(focus>=0?focus:Math.max(0,s.rows.findIndex(valid)));
  }
  video.ontimeupdate=()=>{
    if(!s.video||video.paused||video.seeking)return;
    const i=s.rows.findLastIndex(r=>r.frame!=null&&r.frame<=video.currentTime*s.fps);
    if(i!==index)show(Math.max(0,i),false);
  };
  step.oninput=()=>show(+step.value);
  $('sessionPrev').onclick=()=>show(index-1);
  $('sessionNext').onclick=()=>show(index+1);
  picker.onchange=()=>{
    history.replaceState(null,'','#sessions/'+picker.value);
    loadSession();
  };
  $('sessionExport').onclick=()=>{
    const a=document.createElement('a');
    a.download='courtedge-'+s.mode+'-'+s.id+'.json';
    a.href=URL.createObjectURL(new Blob([JSON.stringify(s,null,2)],{type:'application/json'}));
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  function openRecording(){
    const id=location.hash.split('/')[1];
    picker.value=(sessions.find(item=>item.id===id)||sessions.find(item=>item.mode==='demo')||sessions[0]).id;
    loadSession();
  }
  window.addEventListener('hashchange',()=>{if(location.hash.startsWith('#sessions'))openRecording();});
  openRecording();
})();
