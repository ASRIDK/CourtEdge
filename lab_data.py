"""Immutable Kalshi Challenger samples. No credentials or order endpoints."""
from collections import defaultdict
from decimal import Decimal
import gzip
import json
from pathlib import Path
import re
import subprocess
import time

from database import ROOT
from markets import K,get,read_tape,timestamp

TOURS=('KXATPCHALLENGERMATCH','KXWTACHALLENGERMATCH')
ARCHIVE=ROOT/'data/lab'
FETCH_ERRORS=(subprocess.SubprocessError,ValueError,TypeError,KeyError,ArithmeticError)


def fee(series):
    kind=series.get('fee_type')
    if kind not in ('quadratic','quadratic_with_maker_fees') or Decimal(str(series['fee_multiplier']))!=1:
        raise ValueError('Unrecognized fee schedule')
    return 175 if kind=='quadratic_with_maker_fees' else 0


def fixture(markets):
    if len(markets)!=2:return None
    a,b=sorted(markets,key=lambda m:m['ticker'])
    event=a['event_ticker']
    tour=event.split('-')[0]
    if (tour not in TOURS or not re.fullmatch('[A-Z0-9-]+',event) or a['ticker']==b['ticker']
            or a['yes_sub_title']==b['yes_sub_title'] or a['status']!=b['status']
            or any(m['event_ticker']!=event or m['market_type']!='binary' or
                  not re.fullmatch(event+'-[A-Z0-9]+',m['ticker']) for m in (a,b))):
        return None
    # Use the scheduled expiry available at registration, never count backwards
    # from the eventual match result. Preserve the plan even after a reschedule.
    expiry=int(timestamp(a['expected_expiration_time']))//60*60
    opened=int(timestamp(a['open_time']))
    start=max((opened//60+1)*60,expiry-10800)
    if start>=expiry:return None
    return dict(event=event,tour=tour,ticker=a['ticker'],status=a['status'],
                label=a['yes_sub_title']+' vs '+b['yes_sub_title'],start=start,end=expiry,
                closed=int(timestamp(a['close_time'])) if a['status']=='finalized' else None)


def catalog(tour,status):
    grouped=defaultdict(list)
    response=get(K+'markets',series_ticker=tour,status=status,limit=200)
    for market in response['markets']:
        grouped[market['event_ticker']].append(market)
    result=[]
    for group in grouped.values():
        try:item=fixture(group)
        except FETCH_ERRORS:continue
        if item and item['tour']==tour:result.append(item)
    return sorted(result,key=lambda f:(f['start'],f['event']))


def enroll(epoch,items,instant,limit):
    fixed=epoch['fixed']
    for f in sorted(items,key=lambda i:(i['start'],i['event'])):
        if len(fixed)>=limit:break
        if f['event'] not in fixed and f['status']=='active' and f['start']>instant:
            fixed[f['event']]=dict(f,enrolled=instant)


def settled(plan,finish):
    if finish['status']!='finalized' or any(plan[k]!=finish[k] for k in ('ticker','event','label')):
        raise ValueError('Changed fixture or unfinished match')
    return dict(plan,status='finalized',closed=finish['closed'])


def load(path):
    with gzip.open(path,'rt') as f:return json.load(f)


def archive(root,item,maker):
    path=root/(item['event']+'.json.gz')
    if path.exists():
        saved=load(path)
        if any(saved[k]!=item[k] for k in ('ticker','start','end','event','label')):
            raise ValueError('Existing archive differs from plan')
        return saved
    ticker=item['ticker']
    start=item['start']
    end=min(item['end'],item['closed']//60*60+60)
    quotes={}
    by_minute=defaultdict(list)
    if end>start:
        url=K+'series/'+item['tour']+'/markets/'+ticker+'/candlesticks'
        data=get(url,start_ts=start,end_ts=end,period_interval=1)
        for c in data['candlesticks']:
            t=c['end_period_ts']
            if t<start or t>end or t%60:continue
            prices=[c.get(side,{}).get('close_dollars') for side in ('yes_bid','yes_ask')]
            if not all(prices):continue
            b,a=[Decimal(v)*10000 for v in prices]
            vol=Decimal(str(c['volume_fp']))*100
            if not (0<b<a<10000):continue
            if any(x!=int(x) for x in (b,a,vol)) or t in quotes:raise ValueError('Ambiguous candle')
            quotes[t]=(int(b),int(a),int(vol))
        if not quotes and item['closed']>start+60:raise ValueError('No valid book data')
        if quotes:
            for us,p,q,side,key in read_tape(ticker,start,end):
                minute,elapsed=divmod(us,60000000)
                by_minute[minute*60].append([elapsed,p,q,side,key])
    windows=[]
    unresolved=[]
    for ts in sorted(quotes):
        if ts>=end or ts>=item['closed']:continue
        bid,ask,_=quotes[ts]
        entry=dict(ticker=ticker,time=ts,bid=bid,ask=ask)
        if ts+60 not in quotes:
            unresolved.append(dict(entry,reason='Missing exit quote'))
            continue
        b,a,vol=quotes[ts+60]
        tape=by_minute[ts]
        if sum(t[2] for t in tape)!=vol:
            unresolved.append(dict(entry,reason='Volume mismatch'))
            continue
        windows.append(dict(entry,closeBid=b,closeAsk=a,trades=tape))
    result=dict(item,makerBps=maker,retrieved=int(time.time()),windows=windows,unresolved=unresolved)
    root.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_bytes(gzip.compress(json.dumps(result,separators=(',',':')).encode(),mtime=0))
    tmp.replace(path)
    return result


def collect_history(limit=12,exclude=(),root=ARCHIVE):
    """Fetch at most limit new settled fixtures per series without selecting by P&L or volume."""
    failures=[]
    for tour in TOURS:
        try:
            rate=fee(get(K+'series/'+tour)['series'])
            candidates=catalog(tour,'settled')
        except FETCH_ERRORS as exc:
            failures.append([tour,type(exc).__name__])
            continue
        targets=[f for f in reversed(candidates) if f['status']=='finalized' and
                 f['event'] not in exclude and not (root/(f['event']+'.json.gz')).exists()]
        for item in targets[:limit]:
            try:
                match=archive(root,item,rate)
                print(item['event'],len(match['windows']),'priced,',len(match['unresolved']),'unknown',flush=True)
            except FETCH_ERRORS as exc:
                failures.append([item['event'],type(exc).__name__])
    return failures


if __name__=='__main__':
    print('Fetch failures',collect_history(24))
