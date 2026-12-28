// Run with npx playwright test tests/replay.spec.js --output=/tmp/courtedge-tests
const {createRequire}=require('node:module');
const {test, expect}=createRequire(process.argv[1])('playwright/test');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const file=g=>pathToFileURL(path.resolve(__dirname,'../output/validation/game'+g+'/CourtEdge.html')).href;
const players=pathToFileURL(path.resolve(__dirname,'../output/Players.html')).href;
test.use({channel:'chrome'});

async function checkFrame(page, index) {
  await expect(page.locator('#frame')).toHaveText('Frame '+(index+1)+' / 202');
  await page.waitForFunction(i=>{
    const v=document.querySelector('video');
    return v.readyState>=2 && !v.seeking && Math.floor(v.currentTime*30)===i
      && !document.querySelector('#overlay').hidden;
  }, index, {timeout:5000});
  // Sample the rendered frame independently of the tracking canvas.
  return page.evaluate(()=>{
    const c=document.createElement('canvas');
    c.width=160;c.height=90;
    c.getContext('2d').drawImage(document.querySelector('video'),0,0,160,90);
    return c.toDataURL();
  });
}

test('contact, wind-up and bounce follow the decoded frame after rapid seeks', async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(file(7));
  const initial=await checkFrame(page,0);
  await page.locator('.shot').nth(2).click();
  const contact=await checkFrame(page,74);
  expect(contact).not.toEqual(initial);
  await expect(page.locator('#stroke')).toContainText('Forehand');
  await expect(page.locator('#pace')).toContainText('km/h');
  await page.locator('#prep').click();
  expect(await checkFrame(page,66)).not.toEqual(contact);
  await page.locator('#bounce').click();
  const bounce=await checkFrame(page,92);
  expect(bounce).not.toEqual(contact);
  await page.locator('#matches button').click();
  await checkFrame(page,103);
  await page.locator('#fit').click();
  await expect(page.locator('#lines')).toHaveAttribute('aria-pressed','true');
  const hidden=await page.evaluate(()=>{
    for (const id of ['prep','hit','bounce','prep','hit']) document.getElementById(id).click();
    return document.getElementById('overlay').hidden;
  });
  expect(hidden).toBe(true);
  expect(await checkFrame(page,74)).toEqual(contact);
  await page.locator('#play').click();
  await page.waitForFunction(()=>Number(document.querySelector('#seek').value)>78);
  await page.locator('#play').click();
  expect(errors).toEqual([]);
});

test('weak fit suppresses estimates and exposes extra events on a phone', async({page})=>{
  await page.setViewportSize({width:375,height:812});
  await page.goto(file(5));
  await expect(page.locator('#fitWarning')).toBeVisible();
  await expect(page.locator('#pace')).toHaveText('Pace unavailable');
  await page.getByText('1 extra bounce',{exact:false}).click();
  await expect(page.locator('#frame')).toHaveText('Frame 77 / 191');
  await expect(page.locator('#stroke')).toContainText('Unresolved');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.locator('#clips').selectOption('game2');
  await expect(page.locator('#players')).toContainText('Monfils');
  await expect(page.locator('#fitWarning')).toBeHidden();
});

test('a player’s recovery opens the correct reply and keeps the filters on return',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(players);
  await page.selectOption('#player','Novak Djokovic');
  await expect(page.locator('#scope')).toContainText('4 rallies');
  await expect(page.locator('#routes .route')).toHaveCount(10);
  await page.click('#recovery');
  await expect(page.locator('#routes .route')).toHaveCount(8);
  await expect(page.locator('#delta')).toHaveText('+0.8 m');
  await page.selectOption('#player','Roger Federer');
  await page.getByRole('button',{name:'Laver Cup',exact:true}).click();
  await page.selectOption('#kind','Forehand');
  await expect(page.locator('#shotId')).toHaveText('Laver Cup · Shot 2');
  await page.click('#reply');
  await checkFrame(page,74);
  await page.getByRole('link',{name:/Player analysis/}).click();
  await expect(page.locator('#player')).toHaveValue('Roger Federer');
  await expect(page.locator('#kind')).toHaveValue('Forehand');
  await expect(page.locator('#recovery')).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('#scope')).toHaveText('1 rally · 1 estimated contact');
  await page.click('#open');
  await checkFrame(page,43);
  expect(errors).toEqual([]);
});

test('phone player view opens every contact and handles missing estimates',async({page})=>{
  await page.setViewportSize({width:375,height:812});
  await page.goto(players);
  await page.selectOption('#player','Rumenov');
  await expect(page.locator('#notice')).toHaveText('Court fit needs review');
  await expect(page.locator('#reply')).toBeHidden();
  await expect(page.locator('#delta')).toHaveText('—');
  await page.selectOption('#player','Gaël Monfils');
  await page.selectOption('#kind','Forehand');
  await page.click('#next');
  await expect(page.locator('#shotId')).toHaveText('Eastbourne · Shot 3');
  await page.click('#next');
  await expect(page.locator('#notice')).toHaveText('No paired placement for this contact');
  await page.click('#recovery');
  await expect(page.locator('#notice')).toBeHidden();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.selectOption('#player','Novak Djokovic');
  await page.selectOption('#kind','Backhand');
  const [download]=await Promise.all([page.waitForEvent('download'),page.click('#export')]);
  const dataset=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
  expect(dataset.shots.length).toBeGreaterThan(1);
  expect(dataset.shots.every(s=>s.kind==='Backhand')).toBeTruthy();
});

const research=pathToFileURL(path.resolve(__dirname,'../output/Research.html')).href;
test('execution risk review isolates narrow spreads and time steps stay local',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.setViewportSize({width:390,height:820});
  await page.goto(research+'#paper');
  await page.getByRole('link',{name:/execution risk/i}).click({timeout:3000});
  await expect(page.getByRole('heading',{name:'Execution risk',exact:true})).toBeVisible();
  await expect(page.locator('#quality')).toContainText('Log loss');
  await expect(page.locator('#timing')).toContainText(/sequence|request/i);
  await expect(page.locator('#inventory')).toContainText('Resting hedge');
  await expect(page.locator('#inventory tbody tr')).toHaveCount(2);
  await expect(page.locator('#orderFlow tbody tr')).toHaveCount(2);
  await expect(page.locator('#orderFlow')).toContainText('Prior trades');
  await expect(page.locator('#flowScope')).toContainText('Regular');
  await expect(page.locator('#liveFlow')).toContainText(/recording|recorded/i);
  await page.selectOption('#cost','stress');
  await expect(page.locator('#inventory')).toContainText('Stress');
  await expect(page.locator('#flowScope')).toContainText('Stress');
  await expect(page.locator('#matchFlow')).toContainText(/matches|insufficient/i);
  await page.selectOption('#cost','regular');
  if(await page.locator('#forecastJump').isVisible()){
    await page.locator('#forecastJump').click();
    await expect(page.locator('#signal')).toContainText('Unmatched');
    await page.selectOption('#cost','stress');
    await expect(page.locator('#signal')).toContainText('Expected net');
  }
  await expect(page.locator('#counter')).toContainText('1¢');
  await page.locator('#step').press('Home');
  const start=await page.locator('#stamp').textContent();
  await page.locator('#step').press('End');
  expect(await page.locator('#stamp').textContent()).not.toBe(start);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(errors).toEqual([]);
});
test('paper replay links to a local, mobile-friendly research cycle',async({page})=>{
  await page.setViewportSize({width:375,height:800});
  await page.goto(research+'#paper');
  await page.getByRole('link',{name:/research loop/i}).click({timeout:3000});
  await expect(page.getByRole('heading',{name:'Spread research'})).toBeVisible();
  await expect(page.locator('body')).toContainText('Paper only');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole('link',{name:/back to replay/i}).click();
  await expect(page.locator('#paper')).toBeVisible();
});
test('capture sessions keep local video isolated and show the actual recorded frames',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(research+'#sessions');
  await expect(page.locator('#sessions')).toBeVisible({timeout:1500});
  const {sessions}=JSON.parse(await page.locator('#data').textContent());
  const demo=sessions.find(s=>s.mode==='demo'), live=sessions.find(s=>s.mode==='public'&&s.rows.length>3);
  expect(demo).toBeTruthy();
  await page.selectOption('#sessionPick',demo.id);
  await expect(page.locator('#sessionNote')).toContainText('Synthetic');
  await expect(page.locator('#sessionVideo')).toBeVisible();
  await expect(page.locator('#sessionPlot')).toBeHidden({timeout:1000});
  const i=demo.rows.findIndex(r=>r.motion?.state==='Quiet');
  expect(i).toBeGreaterThan(0);
  await page.locator('#sessionStep').fill(String(i));
  await page.waitForFunction(frame=>{
    const v=document.getElementById('sessionVideo');
    return v.readyState>=2&&!v.seeking&&Math.floor(v.currentTime*30)===frame;
  },demo.rows[i].frame,{timeout:3500});
  await expect(page.locator('#sessionMotion')).toContainText('Quiet');
  await page.click('#sessionNext');
  await expect(page.locator('#sessionStep')).toHaveValue(String(i+1));
  await page.click('#sessionPrev');
  await expect(page.locator('#sessionStep')).toHaveValue(String(i));
  await page.setViewportSize({width:375,height:812});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  if(live){
    await page.selectOption('#sessionPick',live.id);
    await expect(page.locator('#sessionPlot')).toBeVisible();
    expect(page.url()).toContain('#sessions/'+live.id);
    await page.reload();
    await expect(page.locator('#sessionPick')).toHaveValue(live.id);
    await expect(page.locator('#sessionVideo')).toBeHidden();
    await expect(page.locator('#sessionNote')).toContainText('No video');
    await expect(page.locator('#sessionQuotes tr')).toHaveCount(3);
    await page.locator('#sessionStep').press('End');
    await expect(page.locator('#sessionStep')).toHaveValue(String(live.rows.length-1));
    await expect(page.locator('#sessionPosition')).toContainText(live.rows.length+' / '+live.rows.length);
    const [download]=await Promise.all([page.waitForEvent('download'),page.click('#sessionExport')]);
    const result=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
    expect(result.id).toBe(live.id);
    if(result.rows.some(r=>r.scoreMismatch)){
      const first=result.rows.findIndex(r=>r.scoreMismatch);
      await page.locator('#sessionStep').fill(String(first));
      await expect(page.locator('#sessionScoreDetail')).toContainText('differs');
    }
    if(result.rows.some(r=>r.wire)){
      const last=result.rows.findLast(r=>r.wire).wire;
      await page.locator('#sessionPoints button').last().click({timeout:1500});
      await expect(page.locator('#sessionScoreDetail')).toContainText(last.points.join('–'));
    }
    expect(result.linked).toBe(0);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  }
  await page.click('[data-tab="markets"]');
  await expect(page.locator('#sessionExport')).toBeHidden();
  expect(errors).toEqual([]);
});
test('unpriced minutes, post-fill moves and settlement warnings are visible',async({page})=>{
  await page.goto(research+'#paper');
  await expect(page.locator('#coverageNote')).toContainText('unpriced',{timeout:1500});
  await page.click('#missingPanel summary');
  const {paper}=JSON.parse(await page.locator('#data').textContent());
  const wide=paper.unresolved.filter(w=>w.ask-w.bid>=200);
  await expect(page.locator('#missingRows tr')).toHaveCount(wide.length);
  await expect(page.locator('#moveNote')).toContainText('five seconds');
  await page.selectOption('#simMarket',wide[0].ticker);
  await expect(page.locator('#missingRows tr')).toHaveCount(wide.filter(w=>w.ticker===wide[0].ticker).length);
  await page.setViewportSize({width:375,height:812});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.click('[data-tab="markets"]');
  await expect(page.locator('#terms')).toBeVisible();
  await page.locator('#allSummary').click();
  await expect(page.locator('#allNote')).toContainText('different');
});

test('risk review separates the abstaining policy from historical recovery outcomes',async({page})=>{
  await page.goto(research+'#paper');
  await expect(page.locator('#riskHeadline')).toBeVisible({timeout:1500});
  await expect(page.locator('#riskHeadline')).toContainText('No entries');
  await expect(page.locator('#motionNote')).toContainText('swing');
  await page.selectOption('#paperFilter','recovered');
  await expect(page.locator('#fillList')).toContainText('One minute later');
  await expect(page.locator('#orderDecision')).toContainText('No aligned video');
  await page.selectOption('#budget','1');
  await expect(page.locator('#riskReasons')).toContainText('Loss limit');
  await page.setViewportSize({width:375,height:812});
  await page.locator('#riskDetails summary').click();
  await expect(page.locator('#motionNote')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.click('#paperReset');
  await expect(page.locator('#budget')).toHaveValue('10');
});
test('paper trading refreshes the ledger, risk and exported rows when assumptions change',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(research+'#paper');
  await expect(page.locator('#paper')).toBeVisible({timeout:1500});
  await expect(page.locator('#equity path.curve')).toHaveCount(1);
  const baseline=await page.locator('#paperStats').innerText();
  await page.selectOption('#queue','strict');
  expect(await page.locator('#paperStats').innerText()).not.toBe(baseline);
  await page.selectOption('#slip','0');
  await page.selectOption('#paperFilter','open');
  await page.locator('#ledger tr button').first().click();
  await expect(page.locator('#fillList')).toContainText('Exit');
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('#paperExport').click()]);
  const d=JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'));
  expect(d.options.slip).toBe(0);
  expect(d.options.strict).toBe(true);
  expect(d.rows.length).toBeGreaterThan(0);
  expect(d.rows.reduce((a,r)=>a+r.net,0)).toBeCloseTo(d.net,5);
  await expect(page.locator('#ledger tr')).toHaveCount(d.exposed);
  await page.click('#paperReset');
  expect(await page.locator('#paperStats').innerText()).toBe(baseline);
  await page.click('[data-tab="history"]');
  await expect(page.locator('#paperExport')).toBeHidden();
  await expect(page.locator('#marketExport')).toBeVisible();
  await page.evaluate(()=>{location.hash='';});
  await page.evaluate(()=>{location.hash='paper';});
  await expect(page.locator('#paper')).toBeVisible({timeout:1500});
  expect(errors).toEqual([]);
});

test('paper trading on a phone supports quiet windows and manual replay selection',async({page})=>{
  await page.setViewportSize({width:375,height:812});
  await page.goto(research);
  await expect(page.locator('[data-tab="paper"]')).toHaveCount(1,{timeout:1500});
  await page.click('[data-tab="paper"]');
  await page.selectOption('#spread','1');
  await page.selectOption('#paperFilter','quiet');
  await page.locator('#ledger tr button').first().click();
  await expect(page.locator('#fillList')).toContainText('No fill');
  await page.selectOption('#spread','5');
  await page.selectOption('#simMarket',{index:1});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.click('#paperReset');
  await page.locator('#simStep').press('Home');
  await expect(page.locator('#simStep')).toHaveValue('0');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('public quotes are gated and historical spreads are interactive',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.goto(research);
  const {batches,history}=JSON.parse(await page.locator('#data').textContent());
  const keys=Object.keys(batches);
  expect(keys.length).toBeGreaterThan(0);
  await page.locator('#allSummary').click();
  await expect(page.locator('#captureRows tr')).toHaveCount(keys.length);
  await expect(page.locator('#sizeStats tr')).toHaveCount(3);
  for(const key of keys){
    const records=batches[key];
    await page.locator('#captureRows tr[data-batch="'+key+'"] button').click();
    await expect(page.locator('#quotes tr')).toHaveCount(records.length);
    if(records.every(r=>r.status==='Trading paused')){
      await expect(page.locator('#flag')).toHaveText('Trading paused');
      await expect(page.locator('#net')).toHaveText('—');
      await expect(page.locator('#sizeTest')).toBeHidden();
    }
    if(key==='1797501677152'){
      await expect(page.locator('#sizes')).toContainText('Below $1 floor');
      await expect(page.locator('#routeNote')).toContainText('opposite direction');
    }
    await page.selectOption('#filter','raw');
    await expect(page.locator('#quotes tr')).toHaveCount(records.filter(r=>r.raw>0).length);
    await page.selectOption('#filter','eligible');
    const valid=records.filter(r=>r.flag==='Comparable');
    await expect(page.locator('#quotes tr')).toHaveCount(valid.length);
    if(valid.length)await expect(page.locator('#sizeTest')).toBeVisible();
    else await expect(page.locator('#inspector')).toBeHidden();
    await page.selectOption('#filter','conflict');
    const conflicts=records.filter(r=>r.settlement.startsWith('Different'));
    await expect(page.locator('#quotes tr')).toHaveCount(conflicts.length);
    if(conflicts.length){
      await expect(page.locator('#terms')).toContainText('Different');
      await expect(page.locator('#latency')).toContainText('Polymarket quote ages');
    }
  }
  await page.getByRole('button',{name:'Spread history'}).click();
  await expect(page.locator('#historyRows tr')).toHaveCount(Object.keys(history).length);
  expect(await page.locator('#chart rect').count()).toBeGreaterThan(0);
  await page.locator('#time').press('Home');
  await expect(page.locator('#time')).toHaveValue('0');
  await expect(page.locator('#tick')).toContainText('Spread');
  expect(errors).toEqual([]);
});

test('phone library plays annotated footage and opens the indexed broadcast',async({page})=>{
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.setViewportSize({width:375,height:812});
  await page.goto(research);
  await page.getByRole('button',{name:'Match library'}).click();
  await expect(page.locator('#match option')).toHaveCount(28);
  await page.selectOption('#match','2021-usopen-1701');
  await expect(page.locator('#clip option')).toHaveCount(60);
  await expect(page.locator('#audit')).toContainText('256 × 144');
  await expect(page.locator('#movement button').first()).toBeVisible({timeout:1500});
  await page.locator('#movement button').first().click();
  await expect(page.locator('#movementInfo')).toContainText('Next second');
  await page.locator('#events button').nth(1).click();
  await page.waitForFunction(()=>{const v=document.querySelector('#film');return v.readyState>=2 && v.currentTime>0 && !v.seeking},{},{timeout:5000});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole('button',{name:'Broadcasts'}).click();
  const demo=page.locator('.segment').filter({hasText:'1.5–8.4 s'}).filter({hasText:'analyzed'});
  await demo.locator('a').first().click();
  await expect(page.locator('#frame')).toHaveText('Frame 1 / 207');
  expect(errors).toEqual([]);
});
