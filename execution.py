"""Fit the shadow model, optionally sample public depth, and publish an offline diagnostic."""
import argparse
from datetime import datetime,timezone
import fcntl
import json
import subprocess
import time

from database import ROOT
import depth_feed as feed
from depth_replay import review
import fill_risk as risk
from lab_data import load
import research_loop as loop


def enabled(out):
    state=out/'state.json'
    if not state.exists() or (out/'paused').exists():return False
    control=json.loads(state.read_text())
    batch=control.get('active')
    return control.get('passed') is False and (not batch or batch.get('revision')==loop.revision())


def overdue(out, now):
    """Local replays don't count as a check for newly settled or upcoming markets."""
    history = out/'history.jsonl'
    if not history.exists():
        return True
    for line in reversed(history.read_text().splitlines()):
        try:
            row = json.loads(line)
            if row['offline'] is not False:
                continue
            stamp = datetime.fromisoformat(row['timestamp'])
            if stamp.tzinfo is None:
                continue
        except (ValueError, KeyError, TypeError):
            continue
        return now - stamp.timestamp() >= (45 if row.get('errors') else 75) * 60
    return True


def recover(out, now):
    """One fallback review from the calendar job if the interval job missed a run."""
    if not enabled(out) or not overdue(out, now):
        return
    for attempt in range(2):
        try:
            feed.get(feed.K+'exchange/status')
            break
        except (*feed.FETCH_ERRORS, OSError) as exc:
            if attempt or not isinstance(exc, subprocess.CalledProcessError) or exc.returncode not in (6,7,28):
                return dict(status='offline',error=type(exc).__name__)
            time.sleep(15)
    if not enabled(out) or not overdue(out, now):
        return
    try:
        # The original runner still owns its lock, trial identity and decision.
        report = loop.run(out)
    except Exception as exc:
        return dict(status='failed',error=type(exc).__name__)
    if report is None:
        return dict(status='skipped')
    return dict(status='reviewed',cycle=report['cycle'],errors=len(report['errors']))


def capture(seconds):
    market=feed.discover_active()
    if not market:return 'No active public market'
    if feed.stream_ready():
        try:return 'Stream · '+feed.record(market,seconds,mode='stream').name
        except InterruptedError:raise
        except (*feed.FETCH_ERRORS,OSError) as exc:
            return 'Public fallback · '+type(exc).__name__+' · '+feed.record(market,seconds,mode='rest').name
    reason='Stream configuration unavailable' if feed.marker().exists() else 'Public snapshots'
    return reason+' · '+feed.record(market,seconds,mode='rest').name


def page(model,sessions):
    data={k:v for k,v in model.items() if k not in ('predictions','models')}
    if data.get('flowComparison'):
        comparison=data['flowComparison'].copy()
        for key in ('quotes','flow'):
            comparison[key]={k:v for k,v in comparison[key].items() if k!='models'}
        data['flowComparison']=comparison
    data.update(sessions=sessions)
    safe=json.dumps(data,allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    return (ROOT/'execution.html').read_text().replace('@@DATA@@',safe)


def build(model,status):
    summaries=[]
    errors=[]
    blocked=feed.excluded()
    for path in sorted(feed.DEPTH.glob('*.json.gz'),reverse=True):
        if len(summaries)>=12:break
        try:
            m=load(path)
            if m['ticker'].rsplit('-',1)[0] in blocked:continue
            summaries.append(dict(review(m),file=path.name))
        except (ValueError,TypeError,KeyError,OSError,EOFError) as exc:
            errors.append([path.name,type(exc).__name__])
    model=dict(model,status=status,errors=errors)
    stamp=datetime.now(timezone.utc).isoformat(timespec='seconds')
    output=page(model,summaries)
    temp=risk.OUT/'page.tmp'
    temp.write_text(output)
    temp.replace(ROOT/'output/Execution.html')
    loop.save(risk.OUT/'depth.json',dict(timestamp=stamp,status=status,errors=errors,sessions=summaries))
    capture_result=next((x for x in summaries if status.endswith(x['file'])),None)
    line=dict(timestamp=stamp,status=status,errors=errors,recovery=model.get('recovery'),
              liveFlow=capture_result.get('liveFlow') if capture_result else None,
              flowComparison=model.get('flowComparison',{}).get('byMatch'),
              flowSelected=model.get('flowComparison',{}).get('flow',{}).get('selected'),
              metrics=model['metrics'],selected=model['selected'],
              inventory=model.get('inventory',{}).get('check',{}).get('paired'),
              train=len(model['train']),check=len(model['check']),captures=len(summaries))
    with (risk.OUT/'cycles.jsonl').open('a') as f:f.write(json.dumps(line,allow_nan=False)+'\n')
    print(status,len(summaries),'captures',sum(x['samples'] for x in summaries),'book observations',errors)
    return summaries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--scheduled',action='store_true')
    mode.add_argument('--capture',action='store_true')
    args=parser.parse_args()
    if args.scheduled and not enabled(loop.OUT):
        from paper_watch import check
        check()
        return
    risk.OUT.mkdir(exist_ok=True,parents=True)
    with (risk.OUT/'cycle.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        recovery=recover(loop.OUT,time.time()) if args.scheduled else None
        if args.scheduled and not enabled(loop.OUT):
            from paper_watch import check
            check()
            return
        model=risk.train_history()
        if recovery:model['recovery']=recovery
        status='Offline replay'
        if recovery and recovery['status']=='offline':
            status='Public market data unavailable after wake'
        elif args.capture or args.scheduled:
            try:status=capture(180)
            except subprocess.CalledProcessError as exc:status='Market data request failed · curl '+str(exc.returncode)
            except (*feed.FETCH_ERRORS,OSError) as exc:status='Capture failed · '+type(exc).__name__
        build(model,status)


if __name__=='__main__':main()
