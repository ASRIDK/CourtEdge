"""Isolated test of leaving the original hedge resting for one additional minute."""
from depth_replay import fee
from lab_data import ARCHIVE,load
from research_loop import stats


def trade(w,following,maker,stress,extend):
    # All quantities in hundredths and all cash in microdollars until reporting.
    limits=[w['bid'],10000-w['ask']]
    delay=(2 if stress else 1)*1000000
    slip=200 if stress else 100
    ahead=[10000 if stress else 5000]*2
    qty=[0,0]
    credit=[[0],[0]]
    costs=0
    def consume(row,initial):
        nonlocal costs
        for us,px,volume,taker,_ in row['trades']:
            if not 0<=us<60000000:continue
            side=0 if taker=='no' else 1
            if qty[side]>=500:continue
            p=px if side==0 else 10000-px
            if p>limits[side]:continue
            if initial and us<delay:
                if p<limits[side]:break
                continue
            if p<limits[side]:ahead[side]=0
            before=min(ahead[side],volume)
            ahead[side]-=before
            size=min(500-qty[side],volume-before)
            if size:
                qty[side]+=size
                costs+=fee(limits[side],size,175 if stress else maker,credit[side])
    consume(w,True)
    held=bool(extend and max(qty)==500 and min(qty)<500)
    if held:
        # The leading order is exhausted. No new order or additional quantity.
        if (not following or following.get('reason') or following['time']!=w['time']+60
                or following['ticker']!=w['ticker']):
            return dict(net=None,extended=True,filled=True,left=abs(qty[0]-qty[1])/100)
        consume(following,False)
    end=following if held else w
    paired=min(qty)*(10000-sum(limits))
    left=abs(qty[0]-qty[1])
    inventory=0
    if left:
        side=int(qty[1]>qty[0])
        px=max(0,(10000-end['closeAsk'] if side else end['closeBid'])-slip)
        inventory=(px-limits[side])*left
        costs+=fee(px,left,700)
    return dict(net=(paired+inventory-costs)/1e6,filled=bool(max(qty)),left=left/100,extended=held,
                paired=paired/1e6,inventory=inventory/1e6,fees=costs/1e6)


def eligible(w,prior):
    if not prior or prior.get('reason') or w['ask']-w['bid']<200:return False
    bids=asks=0
    for _,p,q,side,_ in prior['trades']:
        if side=='no' and p<=w['bid']:bids+=q
        if side=='yes' and p>=w['ask']:asks+=q
    return min(bids,asks)>=5500


def replay(m,stress,extend):
    rows={r['time']:r for r in m['windows']+m['unresolved']}
    result=dict(orders=0,fills=0,unpriced=0,exposed=0,paired=0.,inventory=0.,fees=0.,
                pricedNet=0.,floor=0.,net=0.,extended=0,completed=0)
    used=0
    earliest=0
    for t,w in sorted(rows.items()):
        if t<earliest or not eligible(w,rows.get(t-60)):continue
        reserve=round(5*(max(w['bid'],10000-w['ask'])/10000+2*(.004375+.01))+.0001,6)
        if round(used+reserve,6)>10:continue
        result['orders']+=1
        if w.get('reason'):x=dict(net=None,extended=False)
        else:x=trade(w,rows.get(t+60),m['makerBps'],stress,extend and t+120<=m.get('end',t+120))
        if x['extended']:
            earliest=t+120
            result['extended']+=1
        if x['net'] is None:
            result.update(unpriced=1,net=None,floor=round(result['pricedNet']-reserve,6))
            break
        result['fills']+=x['filled']
        result['exposed']+=int(x['left']>0)
        result['completed']+=int(x['extended'] and not x['left'])
        for k in ('paired','inventory','fees'):result[k]=round(result[k]+x[k],6)
        used=round(used+max(0,-x['net']),6)
        result['net']=result['floor']=result['pricedNet']=round(result['pricedNet']+x['net'],6)
    return result


def paired(rows,mode):
    a=b=complete=better=worse=0
    for r in rows:
        x,y=(r['rules'][key][mode]['net'] for key in ('minute','resting'))
        if x is None or y is None:continue
        complete+=1
        a+=x
        b+=y
        better+=int(y>x)
        worse+=int(y<x)
    return dict(complete=complete,unknown=len(rows)-complete,minute=round(a,6),resting=round(b,6),
                improvement=round(b-a,6),better=better,worse=worse)


def study(events,root=ARCHIVE):
    rows=[]
    for event in events:
        m=load(root/(event+'.json.gz'))
        if m['event']!=event:raise ValueError('Inventory study identity mismatch')
        rules={k:{mode:replay(m,stress,extend) for mode,stress in [('regular',False),('stress',True)]}
               for k,extend in [('minute',False),('resting',True)]}
        rows.append(dict(event=event,rules=rules))
    def totals(rule,mode):
        return dict(stats(rows,rule,mode),**{k:sum(r['rules'][rule][mode][k] for r in rows)
                                            for k in ('extended','completed')})
    return dict(matches=len(rows),paired={mode:paired(rows,mode) for mode in ('regular','stress')},
                **{rule:{mode:totals(rule,mode) for mode in ('regular','stress')}
                                     for rule in ('minute','resting')})


def compare(model):
    if set(model['train'])&set(model['check']):raise ValueError('Overlapping groups')
    return {key:study(model[key]) for key in ('train','check')}
