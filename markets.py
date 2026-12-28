"""Public GET requests only. Matched quotes are research observations, never orders."""
import argparse
import gzip
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_CEILING
import json
import re
import subprocess
import time
import unicodedata
from urllib.parse import urlencode

from database import ROOT, session, put

K='https://external-api.kalshi.com/trade-api/v2/'
P='https://clob.polymarket.com/'
G='https://gamma-api.polymarket.com/'
SERIES=('KXATPMATCH','KXWTAMATCH','KXATPCHALLENGERMATCH','KXWTACHALLENGERMATCH','KXITFMATCH','KXITFWMATCH')
# Conservative research assumption for marketable Polymarket buys, in dollars.
POLY_FLOOR=D('1')
MODEL_VERSION=3
TAPES=ROOT/'data/tapes'


def now():
    return time.time_ns()//1_000_000


def get(url,**params):
    if not url.startswith((K,P,G)):
        raise ValueError('Unexpected public feed')
    query='?'+urlencode(params) if params else ''
    result=subprocess.run(['curl','-fsS','--max-time','15','-A','CourtEdge/0.5',url+query],
                          capture_output=True,check=True)
    return json.loads(result.stdout)


def norm(s):
    return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',s.lower()))


def timestamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()


def parse_list(v):
    return json.loads(v) if isinstance(v,str) else v


def settlement(k_rules,p_rules):
    """Flag specific conflicts in captured clauses. Never infer equivalence."""
    k,p=(' '.join((rule or '').lower().split()) for rule in (k_rules,p_rules))
    if ('prior to the first point' in k and 'both markets resolve to $0.50 per contract' in k
            and 'if the match does not begin due to a walkover, withdrawal, or cancellation, '
                'this market will resolve to the last fair market price' in p):
        return 'Different walkover payouts'
    if ('prior to the first point' in k and 'both markets resolve to a fair price' in k
            and 'if the match is canceled (not played at all)' in p
            and 'this market will resolve to 50-50' in p.split('if the match is canceled (not played at all)',1)[1].split('.')[0]):
        return 'Different cancellation payouts'
    return 'Unverified settlement'


def match_contracts(kmarkets,events):
    groups=defaultdict(dict)
    for m in kmarkets:
        if m['status']=='active' and m['market_type']=='binary':
            groups[m['event_ticker']][m['ticker']]=m
    pairs=defaultdict(list)
    for key,group in groups.items():
        byname={norm(m['yes_sub_title']):m for m in group.values()}
        if len(group)==len(byname)==2 and all(byname):
            pairs[tuple(sorted(byname))].append(byname)
    unique=defaultdict(dict)
    for event in events:
        if event.get('ended'):
            continue
        for m in event.get('markets',[]):
            if m.get('sportsMarketType')!='moneyline' or not m.get('acceptingOrders') or m.get('closed'):
                continue
            names=parse_list(m.get('outcomes') or [])
            tokens=parse_list(m.get('clobTokenIds') or [])
            if len(names)!=2 or len(tokens)!=2 or not m.get('gameStartTime'):
                continue
            canonical=tuple(sorted(map(norm,names)))
            if len(pairs.get(canonical,[]))!=1:
                continue
            kg=pairs[canonical][0]
            km=kg[norm(names[0])]
            # Expected expiry is an estimate of the end. Reject day-scale discrepancies.
            diff=timestamp(km['expected_expiration_time'])-timestamp(m['gameStartTime'])
            if not -3600<=diff<=6*3600:
                continue
            eventid=km['event_ticker']
            unique[eventid][m['id']]=dict(event=eventid,series=eventid.split('-')[0],
                exchange=km.get('exchange_index'),kalshiPrimary=km.get('rules_primary'),
                ticker=km['ticker'],names=names,tokens=tokens,start=m['gameStartTime'],
                gameId=event.get('gameId'),live=event.get('live') is True,score=event.get('score'),
                title=m['question'],condition=m['conditionId'],slug=event['slug'],
                volume=float(km.get('volume_24h_fp') or 0),fees=m.get('feeSchedule'),
                enabled=m.get('feesEnabled'),polyRules=m.get('description'),
                kalshiRules=km.get('rules_secondary'))
    return sorted([next(iter(v.values())) for v in unique.values() if len(v)==1],
                  key=lambda p:-p['volume'])


def discover():
    def series(key):
        markets=[]
        cursor=''
        for _ in range(6):
            args=dict(series_ticker=key,status='open',limit=100)
            if cursor:args['cursor']=cursor
            data=get(K+'markets',**args)
            markets.extend(data['markets'])
            cursor=data.get('cursor')
            if not cursor:break
        return markets
    with ThreadPoolExecutor(max_workers=4) as pool:
        ks=list(pool.map(series,SERIES))
    events=[]
    for page in range(20):
        args={'closed':'false','tag_id':864,'limit':50}
        if page:args['offset']=50*page
        batch=get(G+'events',**args)
        events.extend(batch)
        if len(batch)<50:break
    return match_contracts([m for group in ks for m in group],events)


def levels(payload,kalshi):
    def clean(rows,reverse=False):
        result=sorted([(D(p),D(s)) for p,s in rows if D(s)>0],reverse=reverse)
        if any(not 0<p<1 or not s.is_finite() for p,s in result):
            raise ValueError('Invalid price or size')
        return result
    if kalshi:
        ob=payload['orderbook_fp']
        bid=clean(ob.get('yes_dollars') or [],True)
        ask=clean([(1-D(p),s) for p,s in (ob.get('no_dollars') or [])])
    else:
        bid=clean([(x['price'],x['size']) for x in payload['bids']],True)
        ask=clean([(x['price'],x['size']) for x in payload['asks']])
    if bid and ask and bid[0][0]>=ask[0][0]:
        raise ValueError('Crossed or locked book')
    return bid,ask


def cost(asks,quantity,rate,quantum,*,kalshi=False):
    """Approximate each consumed price level as one fill of the buy order."""
    remaining=D(quantity)
    total=fees=credit=D(0)
    for p,s in asks:
        n=min(s,remaining)
        total+=p*n
        model=rate*n*p*(1-p)
        if kalshi:
            trade=model.quantize(D('.000001'),rounding=ROUND_CEILING)
            debit=p*n+trade
            rounding=debit.quantize(quantum,rounding=ROUND_CEILING)-debit
            credit+=rounding
            rebate=(min(credit,trade+rounding)//quantum)*quantum
            fees+=trade+rounding-rebate
            credit-=rebate
        else:
            fees+=model.quantize(quantum,rounding=ROUND_CEILING)
        remaining-=n
        if not remaining:
            return total,fees
    return None


def scenario(books,qty,k_rate,p_rate,minimums=(None,None)):
    """Two directions, buying opposing outcomes. Returns cents per paired contract."""
    k,a,b=books
    kno=[(1-p,s) for p,s in k[0]]
    routes=[]
    for side,ka,pa in [(0,k[1],b[1]),(1,kno,a[1])]:
        if not ka or not pa:
            continue
        row=dict(kSide=side,raw=float((1-ka[0][0]-pa[0][0])*100),net=None)
        routes.append(row)
        if k_rate is None or p_rate is None:
            continue
        kc=cost(ka,qty,k_rate,D('.0001'),kalshi=True)
        pc=cost(pa,qty,p_rate,D('.00001'))
        if not (kc and pc):
            row['blocked']='Thin depth'
            continue
        row.update(polySpend=float(pc[0]),avgCost=float(100*(kc[0]+pc[0])/qty),
                   fee=float(100*(kc[1]+pc[1])/qty))
        minimum=minimums[1-side]
        if minimum is not None and qty<D(str(minimum)):
            row['blocked']='Below share minimum'
        elif pc[0]<POLY_FLOOR:
            row['blocked']='Below $1 floor'
        else:
            row['net']=float((1-(sum(kc)+sum(pc))/qty)*100)
    return routes


def evaluate(payload,books):
    """Reprice saved levels without backfilling status or terms from a later capture."""
    qty=payload['qty']
    if payload.get('venueStatus')!='Open':
        payload['flag']=payload.get('venueStatus','Status unknown')
    enabled=payload['flag'] in ('Comparable','Thin depth','Below minimum')
    rates=[D(str(payload[k])) for k in ('kRate','pRate')] if enabled else [None,None]
    sizes=sorted({qty,10,50,100}) if enabled else [qty]
    tests={n:scenario(books,n,*rates,payload.get('minimums',(None,None))) for n in sizes}
    paths=tests[qty]
    best=max((r for r in paths if r['net'] is not None),key=lambda p:p['net'],default={})
    if enabled:
        payload['flag']='Comparable' if best else (
            'Below minimum' if any('polySpend' in p for p in paths) else 'Thin depth')
    payload.update(paths=paths,netRoute=best.get('kSide'),floor=float(POLY_FLOOR),
                   settlement=settlement(payload.get('kalshiRules'),payload.get('polyRules')),
                   sizes=tests if enabled else {},modelVersion=MODEL_VERSION)
    return max((p['raw'] for p in paths),default=None),best.get('net')


def fetch_book(task):
    venue,key,condition=task
    start=now()
    if venue=='Kalshi':
        data=get(K+'markets/'+key+'/orderbook')
        source=None
    else:
        data=get(P+'book',token_id=key)
        if str(data['asset_id'])!=key or data['market'].lower()!=condition.lower():
            raise ValueError('Unexpected outcome token')
        source=int(data['timestamp']) if data.get('timestamp') is not None else None
    received=now()
    return dict(start=start,received=received,source=source,venue=venue,key=key,
                minimum=data.get('min_order_size'),levels=levels(data,venue=='Kalshi'))


def availability(response, exchange):
    states=response.get('exchange_index_statuses',[])
    state=next((x for x in states if x['exchange_index']==exchange),None)
    if not state:
        return 'Status unknown'
    flags=[record.get(key) for record in (response,state) for key in ('exchange_active','trading_active')]
    if False in flags:
        return 'Trading paused'
    return 'Open' if all(x is True for x in flags) else 'Status unknown'


def capture(pair,batch,qty,k_rate):
    tasks=[('Kalshi',pair['ticker'],None)]+[('Polymarket',key,pair['condition']) for key in pair['tokens']]
    with ThreadPoolExecutor(max_workers=4) as pool:
        status=pool.submit(get,K+'exchange/status')
        snapshots=list(pool.map(fetch_book,tasks))
        try:
            response=status.result()
        except (ValueError,subprocess.CalledProcessError):
            response={}
    status_flag=availability(response,pair.get('exchange'))
    observed=max(s['received'] for s in snapshots)
    span=observed-min(s['start'] for s in snapshots)
    ages=[observed-s['source'] if s['source'] is not None else None for s in snapshots[1:]]
    fees=pair['fees'] or {}
    p_rate=D(0) if pair['enabled'] is False else (
        D(str(fees['rate'])) if fees.get('exponent')==1 and 'rate' in fees else None)
    if status_flag!='Open':flag=status_flag
    elif any(not x[0] or not x[1] for x in (s['levels'] for s in snapshots)):
        flag='One-sided'
    elif span>5000:flag='Slow capture'
    elif any(age is None or not -2000<=age<=30000 for age in ages):flag='Check timestamp'
    elif k_rate is None or p_rate is None:flag='Fee unknown'
    else:flag='Comparable'
    cid=batch+'-'+pair['event']
    rows=[]
    for n,s in enumerate(snapshots):
        bid,ask=s['levels']
        rows.append((cid+str(n),batch,s['received'],s['source'],s['venue'],pair['event'],
                     pair['names'][int(n==2)],s['key'],float(bid[0][0]) if bid else None,
                     float(ask[0][0]) if ask else None,float(bid[0][1]) if bid else None,
                     float(ask[0][1]) if ask else None,json.dumps(s['levels'],default=str)))
    payload=dict(**pair,qty=qty,flag=flag,span=span,ages=ages,kRate=k_rate,pRate=p_rate,
                 minimums=[s.get('minimum') for s in snapshots[1:]],venueStatus=status_flag,statusResponse=response)
    raw,net=evaluate(payload,[s['levels'] for s in snapshots])
    return rows,(cid,batch,pair['event'],observed,json.dumps(pair['names']),raw,net,json.dumps(payload,default=str))


def flag_unverified(db):
    # Keep raw observations and scenario inputs. Never assume a later status applied earlier.
    for row in db.execute("SELECT id,capture,event,payload FROM comparisons WHERE json_extract(payload,'$.modelVersion') IS NOT ?",(MODEL_VERSION,)).fetchall():
        payload=json.loads(row['payload'])
        if 'venueStatus' not in payload:
            payload.update(venueStatus='Status unknown',bookCheck=payload['flag'],flag='Status unknown')
        rows=db.execute('SELECT levels FROM books WHERE capture=? AND event=? ORDER BY id',
                        (row['capture'],row['event'])).fetchall()
        if len(rows)==3:
            books=[[[(D(p),D(s)) for p,s in side] for side in json.loads(x['levels'])] for x in rows]
            _,net=evaluate(payload,books)
        else:
            payload.update(flag='Incomplete books',paths=[],sizes={},modelVersion=MODEL_VERSION)
            if not rows and payload['venueStatus']=='Status unknown':
                payload['flag']='Status unknown'
            net=None
        db.execute('UPDATE comparisons SET modeled_gap=?,payload=? WHERE id=?',(net,json.dumps(payload),row['id']))


def sample(pairs,qty):
    batch=str(now())
    rates={}
    success=0
    with session() as db:
        with db:
            flag_unverified(db)
        for pair in pairs:
            key=pair['series']
            try:
                if key not in rates:
                    s=get(K+'series/'+key)['series']
                    rates[key]=(D('.07')*D(str(s['fee_multiplier']))
                                if s.get('fee_type') in ('quadratic','quadratic_with_maker_fees') else None)
                books,row=capture(pair,batch,qty,rates[key])
                with db:
                    put(db,'books',books)
                    put(db,'comparisons',[row])
                success+=1
                details=json.loads(row[-1])
                print(pair['title'],details['flag'],details['settlement'],row[-3:-1],flush=True)
            except (subprocess.CalledProcessError,KeyError,ValueError) as err:
                print('Unavailable',pair['event'],type(err).__name__,flush=True)
    if not success:
        raise RuntimeError('No complete three-book samples. Check venue availability.')


def history(limit):
    markets=get(K+'markets',series_ticker='KXATPMATCH',limit=100)['markets']
    grouped=defaultdict(list)
    for m in markets:
        if m['status']=='finalized':
            grouped[m['event_ticker']].append(m)
    with session() as db:
        for group in list(g for g in grouped.values() if len(g)==2)[:limit]:
            m,other=sorted(group,key=lambda m:m['ticker'])
            end=int(timestamp(m['close_time']))
            start=max(end-3*3600,int(timestamp(m['open_time'])))
            key=m['ticker']
            data=get(K+'series/KXATPMATCH/markets/'+key+'/candlesticks',start_ts=start,end_ts=end,period_interval=1)
            rows=[]
            for c in data['candlesticks']:
                ts=c['end_period_ts']
                bid=c['yes_bid'].get('close_dollars')
                ask=c['yes_ask'].get('close_dollars')
                if ts>end or not bid or not ask or not 0<D(bid)<D(ask)<1:
                    continue
                rows.append((key+'-'+str(ts),key,ts,float(bid),float(ask),float(c['volume_fp']),
                             m['yes_sub_title']+' vs '+other['yes_sub_title']))
            put(db,'candles',rows)
            print('Minute closes',key,len(rows),flush=True)


def read_tape(ticker,start,end,fetch=get):
    """Public on-book trades in [start, end), priced in 1/10000 dollars and 1/100 contracts."""
    cursor=''
    seen=set()
    trades={}
    while True:
        params=dict(ticker=ticker,min_ts=start-1,max_ts=end+1,limit=1000,is_block_trade='false')
        if cursor:params['cursor']=cursor
        data=fetch(K+'markets/trades',**params)
        for t in data['trades']:
            if t['ticker']!=ticker:raise ValueError('Wrong market')
            if t['is_block_trade']:continue
            us=round(timestamp(t['created_time'])*1_000_000)
            if not start*1_000_000<=us<end*1_000_000:continue
            side=t.get('taker_outcome_side') or t.get('taker_side')
            book_side={'yes':'bid','no':'ask'}.get(side)
            if not book_side or t.get('taker_book_side',book_side)!=book_side:
                raise ValueError('Inconsistent trade direction')
            price=D(t['yes_price_dollars'])*10000
            qty=D(t['count_fp'])*100
            if not (0<price<10000 and price==int(price) and qty>0 and qty==int(qty)
                    and D(t['no_price_dollars'])*10000+price==10000):
                raise ValueError('Unexpected trade precision or price')
            key=t['trade_id']
            row=[us,int(price),int(qty),side,key]
            if not key or trades.setdefault(key,row)!=row:
                raise ValueError('Conflicting trade ID')
        cursor=data.get('cursor')
        if not cursor:break
        if cursor in seen:raise ValueError('Repeated trade cursor')
        seen.add(cursor)
    return sorted(trades.values(),key=lambda x:(x[0],x[-1]))


def collect_tapes(db,folder=TAPES,fetch=get):
    folder.mkdir(parents=True,exist_ok=True)
    tickers=db.execute('SELECT ticker,min(end_ts),max(end_ts) FROM candles GROUP BY ticker')
    for ticker,start,end in tickers.fetchall():
        if not re.fullmatch(r'KXATPMATCH-[A-Z0-9-]+',ticker):continue
        path=folder/(ticker+'.json.gz')
        if path.exists():
            saved=json.loads(gzip.decompress(path.read_bytes()))
            if saved['ticker']==ticker and saved['start']<=start and saved['end']>=end:
                print('Cached',ticker,len(saved['trades']),flush=True)
                continue
        trades=read_tape(ticker,start,end,fetch)
        result=dict(ticker=ticker,start=start,end=end,trades=trades)
        tmp=path.with_suffix('.part')
        tmp.write_bytes(gzip.compress(json.dumps(result,separators=(',',':')).encode(),mtime=0))
        tmp.replace(path)
        print('Recorded',ticker,len(trades),flush=True)


if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--limit',type=int,help='Number of live fixtures (default 12, or zero with --tape)')
    a.add_argument('--tape',action='store_true',help='Collect historical trades for the ATP minute closes')
    a.add_argument('--size',type=int,default=10)
    a.add_argument('--rounds',type=int,default=1)
    a.add_argument('--interval',type=int,default=30)
    a.add_argument('--history',type=int,default=0)
    args=a.parse_args()
    if args.limit is None:args.limit=0 if args.tape else 12
    if args.size<1 or args.interval<1 or args.limit<0 or args.history<0 or args.rounds<1:
        a.error('Use a positive size, interval and number of rounds, and a nonnegative market limit.')
    if args.history:history(args.history)
    if args.tape:
        with session() as db:collect_tapes(db)
    if args.limit:
        for i in range(args.rounds):
            if i:time.sleep(args.interval)
            pairs=discover()
            print(len(pairs),'candidate matches',flush=True)
            sample(pairs[:args.limit],args.size)
