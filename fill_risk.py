"""Chronological three-outcome forecasts. This study never updates the registered trial."""
from bisect import bisect_right
from collections import defaultdict,deque
from datetime import datetime,timezone
import json
import math
import subprocess
from statistics import mean

from database import ROOT
import research_loop as loop
from research_loop import NODE

OUT=ROOT/'output/risk'
CLASSES=('none','paired','exposed')
SCENARIOS=('regular','stress')
NAMES=['spreadCents','previousSpreadCents','absoluteMoveCents','distanceFromEvenCents','moveAwayFromEvenCents']
FLOW_NAMES=['logMinAtLimits','logMaxAtLimits','logTotalVolume']


def features(x,use_flow=False):
    if not x.get('prior'):return None
    bid,ask=x['bid'],x['ask']
    b,a=x['prior']
    if not (0<bid<ask<10000 and ask-bid>=200 and 0<b<a<10000):return None
    mid,old=bid+ask-10000,b+a-10000
    values=[(ask-bid)/100,(a-b)/100,abs(mid-old)/200,abs(mid)/200,(abs(mid)-abs(old))/200]
    if use_flow:
        if x.get('flow') is None:return None
        left,right,total=x['flow']
        values.extend(math.log1p(v) for v in (min(left,right),max(left,right),total))
    return values


def fit(rows,scenario,use_flow=False):
    from scipy.sparse import csr_matrix
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    data=[r for r in rows if r[scenario] and features(r,use_flow)]
    labels=[r[scenario]['kind'] for r in data]
    grouped={k:[r for r in data if r[scenario]['kind']==k] for k in CLASSES}
    if len({r['event'] for r in data})<8 or min(map(len,grouped.values()))<5:return None
    values=[features(r,use_flow) for r in data]
    scale=StandardScaler().fit(values)
    # Avoid spurious floating point exceptions in macOS dense matrix multiplication.
    model=LogisticRegression(C=.25,max_iter=500).fit(csr_matrix(scale.transform(values)),labels)
    # Normalize matched returns by the spread at entry. Average unmatched
    # returns already include liquidation, slippage and both fee types.
    payoff={'none':0.,'paired':mean(r[scenario]['net']/features(r)[0] for r in grouped['paired']),
            'exposed':mean(r[scenario]['net'] for r in grouped['exposed'])}
    return dict(n=len(data),useFlow=use_flow,center=scale.mean_.tolist(),scale=scale.scale_.tolist(),
                minimum=list(map(min,zip(*values))),maximum=list(map(max,zip(*values))),
                classes=model.classes_.tolist(),weights=model.coef_.tolist(),offset=model.intercept_.tolist(),
                prior={k:len(v)/len(data) for k,v in grouped.items()},payoff=payoff)


def predict(model,row):
    if model is None:return None
    f=features(row,model.get('useFlow',False))
    if f is None:return None
    z=[(v-c)/s for v,c,s in zip(f,model['center'],model['scale'])]
    scores=[bias+sum(a*b for a,b in zip(w,z)) for w,bias in zip(model['weights'],model['offset'])]
    exps=[math.exp(s-max(scores)) for s in scores]
    prob=dict(zip(model['classes'],[v/sum(exps) for v in exps]))
    ev=prob['paired']*model['payoff']['paired']*f[0]+prob['exposed']*model['payoff']['exposed']
    supported=all(a<=x<=b for a,x,b in zip(model['minimum'],f,model['maximum']))
    return dict(prob=prob,expectedNet=round(ev,6),supported=supported)


def forecast(models,row):
    p={k:predict(models[k],row) for k in SCENARIOS}
    if not all(p.values()):reason='Missing prior quote or insufficient training'
    elif not all(v['supported'] for v in p.values()):reason='Outside training range'
    elif min(v['expectedNet'] for v in p.values())<=0:reason='Costs exceed expected spread'
    else:reason='Positive estimate in both scenarios'
    return dict(**p,eligible=reason.startswith('Positive'),reason=reason)


def metrics(rows,model,scenario='regular'):
    if not model:return None
    pairs=[(r[scenario]['kind'],predict(model,r)['prob']) for r in rows
           if features(r,model.get('useFlow',False)) and r[scenario]]
    if not pairs:return None
    def loss(p,k):return -math.log(max(p[k],1e-12))
    return dict(n=len(pairs),logLoss=mean(loss(p,k) for k,p in pairs),
                priorLogLoss=mean(loss(model['prior'],k) for k,p in pairs),
                actual={k:sum(y==k for y,_ in pairs) for k in CLASSES},
                expected={k:sum(p[k] for _,p in pairs) for k in CLASSES})


def policy(rows,scenario):
    used=defaultdict(float)
    stopped=set()
    fills=orders=unknown=exposed=0
    total=0.
    for r in sorted(rows,key=lambda x:x['time']):
        e=r['event']
        reserve=5*(max(r['bid'],10000-r['ask'])/10000+2*(.004375+.01))+.0001
        if e in stopped or not r['forecast']['eligible'] or used[e]+reserve>10:continue
        orders+=1
        label=r[scenario]
        if not label:
            stopped.add(e)
            unknown+=1
            continue
        fills+=label['kind']!='none'
        exposed+=label['kind']=='exposed'
        total+=label['net']
        used[e]+=max(0,-label['net'])
    return dict(orders=orders,fills=fills,exposed=exposed,unknown=unknown,pricedNet=round(total,6),
                net=None if unknown else round(total,6))


def check_split(train,check):
    if {r['event'] for r in train}&{r['event'] for r in check}:raise ValueError('Repeated fixture')
    if train and check and max(r['time'] for r in train)+60>min(r['time'] for r in check):
        raise ValueError('Overlapping observations')


def study(train,check,use_flow=False):
    check_split(train,check)
    models={k:fit(train,k,use_flow) for k in SCENARIOS}
    predictions=[dict(r,forecast=forecast(models,r)) for r in check]
    return dict(models=models,predictions=predictions,
                missingPrior=sum(not features(r,use_flow) for r in check),
                unknown=sum(r['regular'] is None for r in check),
                metrics={k:metrics(check,models[k],k) for k in SCENARIOS},
                selected={k:policy(predictions,k) for k in SCENARIOS},
                baseline={k:policy([dict(r,forecast={'eligible':True}) for r in check],k) for k in SCENARIOS})


def flow_comparison(train,check):
    """Compare the two fits on identical minutes. Keep unknown exits in the paper policy."""
    check_split(train,check)
    earlier=[r for r in train if features(r,True)]
    later=[r for r in check if features(r,True)]
    base=study(earlier,later)
    extra=study(earlier,later,use_flow=True)
    by_match={}
    for mode in SCENARIOS:
        differences=defaultdict(list)
        for a,b in zip(base['predictions'],extra['predictions'],strict=True):
            pa,pb=a['forecast'][mode],b['forecast'][mode]
            if not (a[mode] and pa and pb):continue
            kind=a[mode]['kind']
            # Positive if the augmented model assigned more probability to the outcome.
            gain=math.log(max(pb['prob'][kind],1e-12))-math.log(max(pa['prob'][kind],1e-12))
            differences[a['event']].append(gain)
        gains=[mean(values) for values in differences.values()]
        by_match[mode]=dict(matches=len(gains),better=sum(x>1e-10 for x in gains),
                            worse=sum(x< -1e-10 for x in gains),meanGain=mean(gains) if gains else None)
    def summary(result):
        return {key:result[key] for key in ('models','metrics','selected')}
    return dict(quotes=summary(base),flow=summary(extra),byMatch=by_match,skipped=len(check)-len(later),
                features=NAMES+FLOW_NAMES,training=len(earlier),checking=len(later))


def quote(row):
    if row.get('gap') or not row.get('yes') or not row.get('no'):return None
    return [row['yes'][0][0],10000-row['no'][0][0]]


class BookHistory:
    """Keep the one-minute lookback off the per-update full-history scan."""
    def __init__(self):
        self.rows=deque()

    def append(self,row):
        t=row['receivedMs']
        if self.rows and t<self.rows[-1][0]:
            self.rows.clear()
        if 'gap' in row:
            self.rows.clear()
            return None
        current=quote(row)
        if self.rows and self.rows[-1][0]==t:self.rows.pop()
        self.rows.append((t,current))
        while len(self.rows)>1 and self.rows[1][0]<=t-60000:
            self.rows.popleft()
        stamp,previous=self.rows[0]
        if current and previous and 60000<=t-stamp<=62000:
            return dict(bid=current[0],ask=current[1],prior=previous)
        return None


def live_input(rows,i):
    t=rows[i]['receivedMs']
    j=bisect_right(rows,t-60000,hi=i,key=lambda r:r['receivedMs'])-1
    if j<0 or t-rows[j]['receivedMs']>62000:return None
    if any('gap' in rows[n] for n in range(j,i+1)):return None
    current,old=quote(rows[i]),quote(rows[j])
    if not current or not old:return None
    return dict(bid=current[0],ask=current[1],prior=old)


def train_history():
    state=json.loads((loop.OUT/'state.json').read_text())
    fixed=(state.get('active') or {}).get('fixed',{})
    paths={p.name.split('.')[0]:p for p in loop.data.ARCHIVE.glob('*.json.gz') if p.name.split('.')[0] not in fixed}
    items=[]
    for p in paths.values():
        m=loop.data.load(p)
        if paths.get(m['event'])!=p:raise ValueError('Unexpected fixture in archive')
        items.append({k:m[k] for k in ('event','start','end')})
    items=sorted(items,key=lambda x:(x['start'],x['event']))[-240:]
    train,check=loop.split(items)
    def load(group):
        data=json.dumps([str(paths[m['event']]) for m in group])
        return json.loads(subprocess.check_output([NODE,str(ROOT/'risk_rows.cjs')],input=data,text=True))
    earlier,later=load(train),load(check)
    report=study(earlier,later)
    report['flowComparison']=flow_comparison(earlier,later)
    report.update(timestamp=datetime.now(timezone.utc).isoformat(timespec='seconds'),features=NAMES,
                  train=[x['event'] for x in train],check=[x['event'] for x in check],
                  purged=len(items)-len(train)-len(check),excluded=len(fixed),revision=loop.revision())
    from inventory import compare
    report['inventory']=compare(report)
    OUT.mkdir(exist_ok=True,parents=True)
    loop.save(OUT/'history.json',report)
    return report


if __name__=='__main__':
    result=train_history()
    print(len(result['train']),'train',len(result['check']),'check',result['purged'],'purged')
    print(json.dumps({k:result[k] for k in ('missingPrior','unknown','metrics','baseline','selected')},indent=2))
