"""Independent overlapping paper probes. The public tape is exclusively for retrospective labels."""
from bisect import bisect_left
from statistics import median,mean

from fill_risk import quote
from live_flow import audit


def fee(px,qty,bps,credit=None):
    """Same microdollar convention as simulator.js. Taker sales are rounded per level."""
    charge=(px*(10000-px)*qty*bps+99999999)//100000000
    change=(1 if credit is None else -1)*px*qty-charge
    rounding=change%100
    if credit is None:return charge+rounding
    credit[0]+=rounding
    rebate=100*(min(credit[0],charge+rounding)//100)
    credit[0]-=rebate
    return charge+rounding-rebate


def replay(m,i,stop=False,stress=False,decision=None):
    rows=m['rows']
    first=rows[i]
    start=first['receivedMs']
    ready=start if decision is None else decision
    def unknown(reason):return dict(status=reason,net=None)
    if m.get('tapeError') or not quote(first):return unknown('Missing input')
    delay=2000 if stress else 1000
    slip=200 if stress else 100
    maker=175 if stress else m['makerBps']
    limits={k:first[k][0][0] for k in ('yes','no')}
    ahead={k:max(first[k][0][1],10000 if stress else 5000) for k in limits}
    credit={k:[0] for k in limits}
    size=dict(yes=0,no=0)
    fees=0
    trigger=None
    end=ready+60000
    prints=m['trades']
    cursor=bisect_left(prints,start*1000,key=lambda tr:tr[0])
    last=start
    for j in range(i+1,len(rows)):
        book=rows[j]
        t=book['receivedMs']
        if book.get('gap') or t<last or t-last>2500:return unknown('Discontinuous book')
        # Ignore all prints at or after cancellation, including same-timestamp ties.
        while cursor<len(prints) and prints[cursor][0]<min(end,t)*1000:
            us,p,volume,taker,_=prints[cursor]
            cursor+=1
            side='yes' if taker=='no' else 'no'
            px=p if side=='yes' else 10000-p
            limit=limits[side]
            if px>limit:continue
            if us<(ready+delay)*1000:
                if px<limit:return dict(status='Stale entry',net=0)
                continue
            if px<limit:ahead[side]=0
            take=min(volume,ahead[side])
            ahead[side]-=take
            qty=min(500-size[side],volume-take)
            if qty>0:
                size[side]+=qty
                fees+=fee(limit,qty,maker,credit[side])
        last=t
        left=abs(size['yes']-size['no'])
        side='yes' if size['yes']>size['no'] else 'no'
        if stop and left and t<end and trigger is None:
            if not book.get(side):return unknown('Missing trigger price')
            if book[side][0][0]<=limits[side]-200:
                trigger=t
                end=min(end,t+delay)
        if t<end:continue
        if not max(size.values()):return dict(status='No fill',net=0)
        # A REST response to an earlier request cannot establish post-cancel depth.
        available=book.get('startMs',book.get('sourceMs'))
        if left and t-end>2500:return unknown('Stale exit')
        if left and (available is None or available<end):continue
        pair=min(size.values())*(10000-sum(limits.values()))
        remaining=left
        gross=0
        for px,depth in book.get(side,[]):
            if not remaining:break
            qty=min(remaining,depth)
            px=max(0,px-slip)
            gross+=(px-limits[side])*qty
            fees+=fee(px,qty,700)
            remaining-=qty
        if remaining:return unknown('Insufficient exit depth')
        return dict(status='Exposed' if left else 'Paired',triggerMs=trigger,exitMs=t,
                    side=side if left else None,left=left/100,exitGross=gross/1e6,
                    pairGross=pair/1e6,fees=fees/1e6,net=(pair+gross-fees)/1e6)
    return unknown('Incomplete follow-up')


def compare(probes,scenario):
    pairs=[p[scenario] for p in probes]
    valid=[(a,b) for a,b in pairs if a['net'] is not None and b['net'] is not None]
    return dict(comparable=len(valid),unknown=len(pairs)-len(valid),
                exposed=sum(a['status']=='Exposed' for a,_ in valid),
                paired=sum(a['status']=='Paired' for a,_ in valid),
                triggered=sum(b.get('triggerMs') is not None for _,b in valid),
                better=sum(a['net']<b['net'] for a,b in valid),worse=sum(a['net']>b['net'] for a,b in valid),
                originalMean=mean(a['net'] for a,_ in valid) if valid else None,
                stopMean=mean(b['net'] for _,b in valid) if valid else None)


def continuity(rows):
    previous=None
    breaks=flags=0
    ages=[]
    for r in rows:
        if r.get('gap') in ('Uncertain source time','Clock discontinuity'):flags+=1
        if r.get('seq') is None:
            previous=None
            continue
        if r.get('kind')=='orderbook_delta' and (r.get('sid'),r['seq'])!=previous:breaks+=1
        previous=(r.get('sid'),r['seq']+1)
        if r.get('sourceMs') is not None:ages.append(r['receivedMs']-r['sourceMs'])
    return dict(sequenceBreaks=breaks,timingFlags=flags,medianUpperAgeMs=median(ages) if ages else None,
                snapshots=sum(r.get('kind')=='orderbook_snapshot' for r in rows))


def review(m):
    rows=m['rows']
    if m['mode']=='stream':
        # A disconnect has no exchange timestamp. It can arrive on the local
        # clock just before the preceding quote's conservative upper bound.
        # Place that gap at the last bound without moving any real observation.
        rows=list(rows)
        for i in range(1,len(rows)):
            before,marker=rows[i-1],rows[i]
            if (marker.get('gap') and 'seq' not in marker and not ('yes' in marker or 'no' in marker)
                    and 'localReceivedMs' in before
                    and before['localReceivedMs']<=marker['receivedMs']<before['receivedMs']):
                rows[i]=dict(marker,receivedMs=before['receivedMs'])
        m=dict(m,rows=rows)
    if any(a['receivedMs']>b['receivedMs'] for a,b in zip(rows,rows[1:])) or any(
        a[0]>b[0] for a,b in zip(m['trades'],m['trades'][1:])):
        raise ValueError('Non-monotonic capture')
    usable=[r for r in rows if quote(r)]
    delays=[r['receivedMs']-r['startMs'] for r in usable if 'startMs' in r]
    predictions=[r for r in rows if 'forecast' in r]
    probes=[]
    narrow=[]
    next_time={True:0,False:0}
    # Apply the same opportunity schedule to both exits, independent of future data.
    for i,r in enumerate(rows):
        t=r['receivedMs']
        if t>rows[-1]['receivedMs']-63000:continue
        prices=quote(r)
        if not prices:continue
        qualifies=prices[1]-prices[0]>=200
        if t<next_time[qualifies]:continue
        p=dict(index=i,timeMs=t,prices=prices,forecast=r.get('forecast'))
        for scenario in ('regular','stress'):
            p[scenario]=[replay(m,i,stop=stop,stress=scenario=='stress') for stop in (False,True)]
        (probes if qualifies else narrow).append(p)
        next_time[qualifies]=t+10000
    # Older captures have no duration field. Flag long interruptions without
    # rewriting the raw book or giving credit for incomplete observations.
    interrupted=m.get('interrupted',False) or any(b['receivedMs']-a['receivedMs']>=60000
                                                 for a,b in zip(rows,rows[1:]))
    return dict(ticker=m.get('ticker'),title=m.get('title'),mode=m['mode'],startMs=m.get('startMs'),
                interrupted=interrupted,liveFlow=audit(m,replay),
                samples=len(rows),twoSided=len(usable),gaps=sum('gap' in r for r in rows),
                continuity=continuity(rows) if m['mode']=='stream' else None,
                trades=len(m['trades']),tapeError=m.get('tapeError'),medianMs=median(delays) if delays else None,
                forecasts=len(predictions),approved=sum(r['forecast']['eligible'] for r in predictions),
                scores={str(i):row['forecast'] for i,row in enumerate(rows) if 'forecast' in row},
                modelTime=m.get('modelTime'),eligible=len(probes),probes=probes,
                narrow=dict(probes=narrow,regular=compare(narrow,'regular'),stress=compare(narrow,'stress')),
                regular=compare(probes,'regular'),stress=compare(probes,'stress'),
                top=[[r['receivedMs'],*quote(r),r['yes'][0][1],r['no'][0][1]] if quote(r) else [r['receivedMs'],None,None,0,0]
                     for r in rows])
