"""Local, one-shot notification after replaying a completed prospective paper batch."""
import fcntl
import json
import re
import subprocess

import research_loop as loop


def notify(message):
    # Fixed script, data only in argv. No external recipients or account access.
    script='on run argv\n display notification (item 1 of argv) with title "CourtEdge"\nend run'
    subprocess.run(['/usr/bin/osascript','-e',script,message],timeout=10,check=True,capture_output=True)


def verify(state):
    if state.get('passed') is not True or state.get('active') or not state.get('completed'):return
    batch=state['completed'][-1]
    if (batch['number']!=len(state['completed']) or batch['revision']!=loop.revision()
            or batch.get('missing') or not batch['result']['passed']):return
    fixed=batch['fixed']
    if len(fixed)!=loop.BATCH or any(not re.fullmatch('[A-Z0-9-]+',event) for event in fixed):return
    if any(set(fixed).intersection(other['fixed']) for other in state['completed'][:-1]):return
    paths=[loop.data.ARCHIVE/(event+'.json.gz') for event in fixed]
    rows=loop.evaluate(paths,batch['model'])
    history,future=loop.partition(rows,{'active':batch})
    if history or set(fixed)!={row['event'] for row in future}:return
    fresh=loop.gate(future,batch['rule'],batch['number'])
    if fresh['passed'] and fresh==batch['result']:return batch


def check(out=loop.OUT):
    if not (out/'state.json').is_file() or (out/'paused').exists():return False
    try:
        state=json.loads((out/'state.json').read_text())
        if state.get('passed') is not True:return False
        with (out/'notice.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            marker=out/'notified.json'
            if marker.exists():return False
            batch=verify(state)
            if not batch:return False
            result=batch['result']
            message=(f"Paper batch {batch['number']} passed on {loop.BATCH} fresh matches. "
                     f"Net +${result['regular']['net']:.2f} and stress +${result['stress']['net']:.2f}. "
                     "Review CourtEdge Lab. No real orders.")
            if (out/'paused').exists():return False
            notify(message)
            loop.save(marker,dict(number=batch['number'],revision=batch['revision'],message=message))
            return True
    except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError):
        return False
