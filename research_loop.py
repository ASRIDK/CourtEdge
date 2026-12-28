"""Reproduce the paper strategy search and evaluate a frozen rule on future fixtures."""
from datetime import datetime,timezone
import argparse
import fcntl
import hashlib
import json
from math import comb
from pathlib import Path
import shutil
import subprocess
import time

import lab_data as data
from database import ROOT

OUT=ROOT/'output/lab'
BATCH=30
NODE=shutil.which('node') or '/usr/local/bin/node'


def save(path,payload):
    encoded=json.dumps(payload,allow_nan=False,indent=2,ensure_ascii=False)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(encoded)
    tmp.replace(path)


def initial():
    return dict(cycles=0,active=None,completed=[],passed=False)


def revision():
    hasher=hashlib.sha256()
    for name in ('lab.cjs','simulator.js','lab_data.py','markets.py','research_loop.py'):
        hasher.update((ROOT/name).read_bytes())
    return hasher.hexdigest()


def split(rows):
    """Split by scheduled window, purging any training observation spanning the boundary."""
    ordered=sorted(rows,key=lambda r:(r['start'],r['event']))
    if not ordered:return [],[]
    boundary=ordered[int(len(ordered)*.7)]['start']
    return [r for r in ordered if r['end']<=boundary],[r for r in ordered if r['start']>=boundary]


def stats(rows,key,scenario):
    samples=[r['rules'][key][scenario] for r in rows]
    fields=('orders','fills','unpriced','exposed','fees','paired','inventory','floor','pricedNet')
    s={name:round(sum(x[name] for x in samples),6) for name in fields}
    s['net']=None if s['unpriced'] else s['pricedNet']
    s['filledMatches']=sum(x['fills']>0 for x in samples)
    pnl=[x['floor'] for x in samples]
    s['wins']=sum(v>0 for v in pnl)
    s['losses']=sum(v<0 for v in pnl)
    s['withoutBest']=round(s['floor']-max([0]+pnl),6)
    equity=peak=dd=0
    for v in pnl:
        equity+=v
        peak=max(peak,equity)
        dd=max(dd,peak-equity)
    s['drawdown']=round(dd,6)
    n=s['wins']+s['losses']
    s['signP']=sum(comb(n,k) for k in range(s['wins'],n+1))/2**n if n else 1.
    return s


def rank(rows):
    if not rows:return []
    result=[]
    for key,rule in rows[0]['rules'].items():
        a,b=[stats(rows,key,scenario) for scenario in ('regular','stress')]
        evidence=min(a['fills'],b['fills'])>=8 and min(a['filledMatches'],b['filledMatches'])>=3
        robust=min(a['withoutBest'],b['withoutBest'])
        result.append(dict(id=key,label=rule['label'],regular=a,stress=b,evidence=evidence,
                           score=robust,positive=evidence and robust>0 and not (a['unpriced'] or b['unpriced'])))
    return sorted(result,key=lambda r:(r['positive'],r['evidence'],r['score']),reverse=True)


def learn(rows):
    """Use one action per market context, or abstain when no action survives stress."""
    policy={}
    for name in sorted({k for r in rows for k in r['contexts']}):
        subset=[dict(rules=r['contexts'][name]) for r in rows if name in r['contexts']]
        best=rank(subset)[0]
        if best['positive']:policy[name]=best['id']
    return policy


def gate(rows,key,number):
    # One planned look per non-overlapping batch. The alpha allocation over
    # repeated trials sums to .05. A sign check concerns frequency, not mean P&L.
    checks={s:stats(rows,key,s) for s in ('regular','stress')}
    alpha=.05/(number*(number+1))
    reasons=[]
    if len(rows)!=BATCH or len({r['event'] for r in rows})!=BATCH:reasons.append('Incomplete cohort')
    for name,s in checks.items():
        if s['unpriced']:reasons.append(name+' has unknown exits')
        if s['fills']<60 or s['filledMatches']<15:reasons.append(name+' has too few fills')
        if s['withoutBest']<=0:reasons.append(name+' fails without its best fixture')
        if s['signP']>alpha:reasons.append(name+' fails the match sign test')
    return dict(passed=not reasons,reasons=reasons,limit=alpha,**checks)


def freeze(state,selection,model,now,code):
    active=state['active']
    if active:
        if active['revision']!=code:
            raise ValueError('Frozen experiment code changed. Review the existing record before continuing.')
        return active
    candidates=rank(selection)
    # Even if the best candidate loses, log a paper-only forward comparison.
    # An abstaining strategy cannot win by producing zero exposure.
    best=next((x for x in candidates if x['evidence']),None)
    if best is None:return None
    active=dict(number=len(state['completed'])+1,created=now,revision=code,
                rule=best['id'],label=best['label'],model=model,fixed={},selection=best)
    state['active']=active
    return active


def partition(rows,state):
    active=state['active']
    fixed=active['fixed'] if active else {}
    history,future=[],[]
    for r in rows:
        if r['event'] not in fixed:
            history.append(r)
            continue
        plan=fixed[r['event']]
        if not active['created']<=plan['enrolled']<plan['start']==r['start']:
            raise ValueError('Prospective sample registered too late or modified')
        if any(plan.get(k)!=r.get(k) for k in ('ticker','end','label','makerBps','enrolled')):
            raise ValueError('Prospective sample identity changed')
        future.append(r)
    return history,future


def evaluate(paths,policy):
    if not paths:return []
    p=subprocess.run([NODE,str(ROOT/'lab.cjs')],input=json.dumps(dict(paths=list(map(str,paths)),policy=policy)),
                     capture_output=True,text=True,check=True)
    return sorted(json.loads(p.stdout),key=lambda r:(r['start'],r['event']))


def recent(paths,state,limit=240):
    # Keep a lightweight timestamp index. Historical tapes remain on disk.
    starts=state.setdefault('starts',{})
    fixed=(state['active'] or {}).get('fixed',{})
    pending=[]
    history=[]
    for path in paths:
        event=path.name.split('.')[0]
        if event in fixed:
            pending.append(path)
            continue
        if event not in starts:starts[event]=data.load(path)['start']
        history.append((starts[event],event,path))
    return [p for _,_,p in sorted(history)[-limit:]]+pending


def analysis(paths,state):
    all_rows=evaluate(paths,{})
    history,future=partition(all_rows,state)
    train,test=split(history)
    fit,selection=split(train)
    model=learn(fit)
    files={p.name.split('.')[0]:p for p in paths}
    def replay(rows,policy):
        if not policy:return rows
        return evaluate([files[r['event']] for r in rows],policy)
    selection=replay(selection,model)
    test=replay(test,model)
    active=state['active']
    future=replay(future,active['model'] if active else {})
    evaluation=rank(selection)
    best=next((r for r in evaluation if r['evidence']),None)
    holdout=rank(test)
    observed=next((r for r in holdout if best and r['id']==best['id']),None)
    summary=dict(matches=len(history),minutes=sum(r['minutes'] for r in history),gaps=sum(r['gaps'] for r in history),
                 fit=len(fit),selection=len(selection),test=len(test),purged=len(history)-len(fit)-len(selection)-len(test),
                 model=model,ranking=evaluation,candidate=best,holdout=observed,comparisons=holdout)
    if test:summary['testFrom']=test[0]['start']
    return summary,selection,future


def rate(tour):
    return data.fee(data.get(data.K+'series/'+tour)['series'])


def register(batch,seen,errors):
    if len(batch['fixed'])>=BATCH:return
    available=[]
    for tour in data.TOURS:
        try:
            maker=rate(tour)
            items=data.catalog(tour,'open')
            available.extend(dict(i,makerBps=maker) for i in items if i['event'] not in seen)
        except data.FETCH_ERRORS as exc:
            errors.append([tour+' registration',type(exc).__name__])
    data.enroll(batch,available,int(time.time()),BATCH)


def retrieve(batch,errors):
    now=int(time.time())
    for tour in data.TOURS:
        due=[p for p in batch['fixed'].values() if p['tour']==tour and p['start']<now
             and not (data.ARCHIVE/(p['event']+'.json.gz')).exists()]
        if not due:continue
        try:
            current=rate(tour)
            finished={m['event']:m for m in data.catalog(tour,'settled')}
        except data.FETCH_ERRORS as exc:
            errors.append([tour+' follow-up',type(exc).__name__])
            continue
        attempts=0
        # Rotate repeatedly failing items behind those still awaiting their first attempt.
        for plan in sorted(due,key=lambda x:(x.get('attempts',0),x['end'],x['event'])):
            event=plan['event']
            if event not in finished and now<plan['end']+3600:continue
            if attempts>=4:break
            attempts+=1
            plan['attempts']=plan.get('attempts',0)+1
            try:
                match=finished.get(event)
                if not match:
                    reply=data.get(data.K+'events/'+event)
                    match=data.fixture(reply.get('markets') or reply['event']['markets'])
                if not match or match['status']!='finalized':continue
                if current!=plan['makerBps']:raise ValueError('Fee terms changed')
                data.archive(data.ARCHIVE,data.settled(plan,match),current)
            except data.FETCH_ERRORS as exc:
                errors.append([event,type(exc).__name__])


def review(state,future,now,finalize=True):
    batch=state['active']
    if not batch:return None
    fixed=batch['fixed']
    missing=sorted(set(fixed)-{r['event'] for r in future})
    key=batch['rule']
    trial=dict(number=batch['number'],rule=key,label=batch['label'],registered=len(fixed),
               evaluated=len(future),target=BATCH,missing=missing,
               regular=stats(future,key,'regular'),stress=stats(future,key,'stress'),result=None)
    if not finalize or len(fixed)<BATCH:return trial
    if missing and now<max(p['end'] for p in fixed.values())+48*3600:return trial
    result=gate(future,key,batch['number'])
    if missing:
        result['passed']=False
        result['reasons'].append('Missing registered matches after 48 hours')
    trial['result']=result
    state['completed'].append(dict(batch,result=result,missing=missing,finished=now))
    state.update(active=None,passed=result['passed'])
    return trial


def diagnosis(summary,trial,errors):
    observed=summary['holdout']
    notes=[]
    if observed:
        s=observed['regular']
        if s['fills']:
            direction='lost' if s['inventory']<0 else 'earned'
            notes.append(f"{s['exposed']} of {s['fills']} filled minutes left unmatched contracts. "
                         f"Matched contracts earned ${s['paired']:.4f}, unmatched contracts {direction} "
                         f"${abs(s['inventory']):.4f} and fees cost ${s['fees']:.4f} on the priced subset.")
            if s['inventory']-s['fees'] < -s['paired']:
                notes.append('Closing costs and inventory losses erased the spread. Compare the prior-volume and short-lived quotes.')
        else:notes.append('No filled minutes on the historical check. Zero exposure cannot establish an edge.')
        if s['unpriced']:notes.append('At least one exit is missing. The full result is unknown.')
    if errors:notes.append(f'{len(errors)} requests failed. Missing registrations stay in the batch.')
    if trial and trial['result']:
        if trial['result']['passed']:action='Paper checks passed. Collection has stopped for independent review.'
        else:action='Batch rejected. Refit using completed matches at the next cycle.'
    elif trial:
        action=('Register upcoming matches' if trial['registered']<BATCH else 'Wait for the registered markets to settle')
        action+=' and keep the rule fixed until the batch closes.'
    elif summary['candidate']:action='Run an online cycle to register future matches.'
    else:action='Collect more matches before selecting a rule.'
    return dict(notes=notes,next=action)


def run(out=OUT,offline=False):
    from lab_report import render
    out.mkdir(parents=True,exist_ok=True)
    path=out/'state.json'
    with (out/'run.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return None
        state=json.loads(path.read_text()) if path.exists() else initial()
        if (out/'paused').exists() or state['passed']:return None
        code=revision()
        active=state['active']
        errors=[]
        seen={e for b in state['completed'] for e in b['fixed']}
        if active:
            freeze(state,[],{},0,code)
            seen.update(active['fixed'])
            if not offline:retrieve(active,errors)
        if not offline:
            errors.extend(data.collect_history(limit=2,exclude=seen,root=data.ARCHIVE))
        paths=sorted(data.ARCHIVE.glob('*.json.gz'))
        summary,selection,future=analysis(recent(paths,state),state)
        if not offline:
            active=freeze(state,selection,summary['model'],int(time.time()),code)
            if active:
                seen.update(p.name.split('.')[0] for p in paths)
                register(active,seen,errors)
        now=int(time.time())
        trial=review(state,future,now,finalize=not offline)
        state['cycles']+=1
        stamp=datetime.fromtimestamp(now,timezone.utc).isoformat(timespec='seconds')
        summary.update(cycle=state['cycles'],timestamp=stamp,revision=code,trial=trial,offline=offline,
                       passed=state['passed'],errors=errors,completed=len(state['completed']),
                       **diagnosis(summary,trial,errors))
        history=out/'history.jsonl'
        record={k:summary[k] for k in ('cycle','timestamp','revision','matches','offline','errors','notes','next','model')}
        record.update(candidate=summary['candidate'],holdout=summary['holdout'],trial=trial)
        if trial:record['trial']={k:v for k,v in trial.items() if k!='missing'}
        # The state is authoritative. Reports can be rebuilt from the local tapes.
        page=render(summary)
        save(path,state)
        save(out/'latest.json',summary)
        with history.open('a') as file:file.write(json.dumps(record,allow_nan=False)+'\n')
        tmp=out/'report.tmp'
        tmp.write_text(page)
        tmp.replace(out.parent/'Lab.html')
        return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    for mode in ('offline','scheduled','once','pause','resume','status'):
        group.add_argument('--'+mode,action='store_true')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    pause=OUT/'paused'
    if args.pause:pause.touch()
    if args.resume:pause.unlink(missing_ok=True)
    if args.pause or args.resume or args.status:
        last=OUT/'latest.json'
        report=json.loads(last.read_text()) if last.exists() else {}
        print('Paused' if pause.exists() else 'Stopped for review' if report.get('passed') else 'Enabled')
    else:
        try:
            report=run(offline=args.offline)
        except Exception as exc:
            save(OUT/'error.json',dict(at=int(time.time()),error=type(exc).__name__,reason=str(exc)[:300]))
            raise
        if not report:return
        (OUT/'error.json').unlink(missing_ok=True)
    print(json.dumps({k:report[k] for k in ('cycle','timestamp','matches','trial','notes','next','errors') if k in report},indent=2))
    if (OUT/'error.json').exists():print((OUT/'error.json').read_text())


if __name__=='__main__':main()

