"""Generate the offline research dashboard from a consistent database snapshot."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
from statistics import median

from database import ROOT, session
from markets import flag_unverified, settlement, timestamp, TAPES
from courtside import sessions

OUT=ROOT/'output'


def paper_input(series,folder=TAPES):
    """Reconcile the minute following each signal with the public trade archive."""
    windows=[]
    unresolved=[]
    counts=dict(tickers=0,prints=0,gaps=0,missing=0,mismatch=0)
    for ticker,market in series.items():
        path=folder/(ticker+'.json.gz')
        tape=json.loads(gzip.decompress(path.read_bytes())) if path.exists() else None
        minutes=defaultdict(list)
        if tape:
            if tape['ticker']!=ticker:raise ValueError('Mislabeled trade file')
            counts['tickers']+=1
            counts['prints']+=len(tape['trades'])
            for us,price,qty,side,key in tape['trades']:
                minute,offset=divmod(us,60_000_000)
                minutes[minute*60].append([offset,price,qty,side,key])
        quotes={s:(b,a,v) for s,b,a,v in market['data']}
        for ts,(bid,ask,_) in quotes.items():
            # Entry exists before we learn whether the next minute can be reconstructed.
            entry=dict(ticker=ticker,label=market['label'],time=ts,
                       bid=round(bid*10000),ask=round(ask*10000))
            if ts+60 not in quotes:
                counts['gaps']+=1
                unresolved.append(dict(entry,reason='Missing exit quote'))
                continue
            if not tape or not tape['start']<=ts<=tape['end']-60:
                counts['missing']+=1
                unresolved.append(dict(entry,reason='Missing trade coverage'))
                continue
            end_bid,end_ask,volume=quotes[ts+60]
            trades=minutes[ts]
            if sum(t[2] for t in trades)!=round(volume*100):
                counts['mismatch']+=1
                unresolved.append(dict(entry,reason='Volume mismatch'))
                continue
            windows.append(dict(entry,closeBid=round(end_bid*10000),
                                closeAsk=round(end_ask*10000),trades=trades))
    for group in (windows,unresolved):
        group.sort(key=lambda w:(w['time'],w['ticker']))
    data=dict(**counts,windows=windows,unresolved=unresolved)
    from vision_guard import attach
    attach(data)
    return data


def history_stats(series):
    spreads=[]
    returns=followed=0
    for series_rows in series.values():
        prev=None
        for ts,bid,ask,_ in series_rows['data']:
            spread=round((ask-bid)*100,4)
            spreads.append(spread)
            if prev and ts-prev[0]==60 and prev[1]>=2:
                followed+=1
                returns+=spread==1
            prev=(ts,spread)
    return dict(observed=len(spreads),one=spreads.count(1),median=median(spreads) if spreads else None,
                followed=followed,returns=returns)


def size_stats(batches):
    """Count each event once per capture and size, taking the better eligible direction."""
    opened=[r for rows in batches.values() for r in rows if r['status']=='Open']
    result=[]
    for qty in ('10','50','100'):
        values=[]
        excluded=0
        for r in opened:
            paths=r['sizes'].get(qty,[])
            eligible=[p['net'] for p in paths if p['net'] is not None]
            if eligible:values.append(max(eligible))
            if not any(n>0 for n in eligible) and any(
                p.get('blocked')=='Below $1 floor' and p['avgCost']+p['fee']<100 for p in paths
            ):
                excluded+=1
        result.append(dict(pairs=int(qty),observations=len(values),aboveZero=sum(n>0 for n in values),
                           excludedByFloor=excluded,best=max(values,default=None),
                           median=median(values) if values else None))
    return result


def report(db):
    audit=OUT/'archive_audit.json'
    checks=json.loads(audit.read_text()) if audit.is_file() else {}
    preview=OUT/'vision-samples.json'
    movement=json.loads(preview.read_text()) if preview.is_file() else {}
    candles={}
    for r in db.execute('SELECT * FROM candles ORDER BY end_ts DESC'):
        s=candles.setdefault(r['ticker'],dict(label=r['description'],data=[]))
        s['data'].append([r['end_ts'],r['bid'],r['ask'],r['volume']])
    for series in candles.values():
        series['data'].reverse()
    batches=defaultdict(list)
    quotes=defaultdict(list)
    for r in db.execute('SELECT * FROM books ORDER BY id'):
        quotes[r['capture'],r['event']].append({k:r[k] for k in ('venue','outcome','bid','ask','bid_size','ask_size','source_ms','received_ms','contract')})
    for r in db.execute('SELECT * FROM comparisons ORDER BY observed_ms DESC'):
        payload=json.loads(r['payload'])
        flag=payload['flag'] if 'venueStatus' in payload else 'Status unknown'
        path=max(payload['paths'],key=lambda p:p['raw'],default={})
        batches[r['capture']].append(dict(title=payload['title'],names=payload['names'],event=r['event'],
              time=r['observed_ms'],raw=r['raw_gap'],net=r['modeled_gap'] if flag=='Comparable' else None,
              flag=flag,span=payload['span'],qty=payload['qty'],books=quotes[r['capture'],r['event']],
              status=payload.get('venueStatus','Status unknown'),netRoute=payload.get('netRoute'),sizes=payload.get('sizes',{}),
              settlement=settlement(payload.get('kalshiRules'),payload.get('polyRules')),
              scheduledMs=round(timestamp(payload['start'])*1000) if payload.get('start') else None,
              minimums=payload.get('minimums'),kPrimary=payload.get('kalshiPrimary'),ages=payload['ages'],
              route=path.get('kSide'),slug=payload['slug'],kRules=payload.get('kalshiRules'),pRules=payload.get('polyRules')))
    matches={}
    for r in db.execute('SELECT * FROM matches ORDER BY id DESC'):
        matches[r['id']]=dict(name=r['p1']+' vs '+r['p2'],p1=r['p1'],p2=r['p2'],points=[],clips=[])
    for r in db.execute('SELECT * FROM points ORDER BY match_id,ordinal'):
        matches[r['match_id']]['points'].append([r[k] for k in
            ('ordinal','elapsed','set_no','games1','games2','score1','score2','server','winner','serve_kmh','set_winner')])
    labels=defaultdict(list)
    for r in db.execute('SELECT * FROM labels ORDER BY clip_id,ms'):
        labels[r['clip_id']].append([r['ms'],r['action'],r['detail']])
    for r in db.execute('SELECT * FROM clips ORDER BY start_frame'):
        matches[r['match_id']]['clips'].append(dict(path=r['source_path'] if r['cached'] else None,
            movement=movement.get(r['source_path'],[]),
            start=r['start_frame'],fps=r['fps'],events=labels[r['id']],audit=checks.get(r['source_path'])))
    segments=[]
    for r in db.execute('''SELECT s.*,r.replay FROM segments s LEFT JOIN rallies r ON r.id=s.rally_id
                            ORDER BY source_id,start_frame'''):
        item=dict(r)
        item['folder']='broadcast/'+r['source_id'][:16]+'/'+str(r['start_frame'])+'/'
        segments.append(item)
    return dict(history=candles,stats=history_stats(candles),batches=batches,sizeStats=size_stats(batches),paper=paper_input(candles),
                matches=matches,segments=segments,sessions=sessions())


def main():
    with session() as db:
        db.execute('BEGIN')
        flag_unverified(db)
        result=report(db)
    code='\n'.join((ROOT/file).read_text() for file in ('simulator.js','research.js','paper.js','sessions.js'))
    template=(ROOT/'research.html').read_text().replace('@@JS@@',code)
    payload=json.dumps(result,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    (OUT/'Research.html').write_text(template.replace('@@DATA@@',payload.replace('<',r'\u003c')))
    summary={k:result[k] for k in ('stats','sizeStats','batches','history')}
    (OUT/'market-study.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    (OUT/'paper-input.json').write_text(json.dumps(result['paper'],ensure_ascii=False,separators=(',',':'),allow_nan=False))
    (OUT/'sessions.json').write_text(json.dumps(result['sessions'],ensure_ascii=False,indent=2,allow_nan=False))
    print(result['stats'],len(result['batches']),'batches,',len(result['matches']),'matches')
    if (ROOT/'data/lab').is_dir():
        from research_loop import run
        review=run(offline=True)
        if review:print('Paper review',review['cycle'],*review['notes'],review['next'])


if __name__=='__main__':
    main()
