"""Time-stamped local sessions for tennis video and public exchange books. GET only."""
import argparse
from bisect import bisect_right
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
import time
from threading import Event,Thread
from uuid import uuid4

from database import ROOT
from markets import (G,K,availability,discover,fetch_book,get,match_contracts,
                     now,settlement,timestamp)
from session_video import digest,feed_clock,motion_at,record_video

SESSIONS=ROOT/'output/sessions'
ERRORS=(ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError,ArithmeticError)


def phase(event):
    if event.get('ended') or event.get('closed'):return 'Ended'
    return 'Live' if event.get('live') is True else 'Unconfirmed'


def events(event,slug):
    if not re.fullmatch(r'KX[A-Z]+MATCH-[A-Z0-9-]+',event) or not re.fullmatch(r'[a-z0-9-]+',slug):
        raise ValueError('Expected a tennis event ticker and a Polymarket slug')
    return K+'events/'+event,G+'events/slug/'+slug


def identify(event,slug):
    k,p=events(event,slug)
    pairs=match_contracts(get(k)['markets'],[get(p)])
    if len(pairs)!=1 or pairs[0]['event']!=event or pairs[0]['slug']!=slug:
        raise ValueError('No unique active pair for these fixtures')
    return pairs[0]


def quality(r):
    if r['state']=='Ended':return 'Ended'
    if r['errors']:return 'Incomplete'
    if not r['sameGame']:return 'Identity mismatch'
    if r['venue']!='Open':return r['venue']
    if r['state']!='Live':return 'Play unconfirmed'
    if not r['score']:return 'No score'
    if r['clockErrorMs']>250 or not 0<=r['knownMs']-r['startMs']<=5000:return 'Check clock'
    for book in r['books']:
        if not book or not all(book['levels']):return 'One-sided'
        if not book['start']<=book['received']<=r['knownMs']:return 'Check clock'
        if book['venue']=='Polymarket':
            src=book['source']
            if src is None or src>book['received'] or r['knownMs']-src>5000:return 'Check clock'
    return 'Ready'


def timed(fn,arg):
    value=fn(arg)
    return value,now()


def poll(pair):
    """Fetch independently, retaining failed requests as explicit gaps."""
    k,p=events(pair['event'],pair['slug'])
    jobs={'event':(get,k),'score':(get,p),'exchange':(get,K+'exchange/status'),
          'kalshi':(fetch_book,('Kalshi',pair['ticker'],None)),
          'polyA':(fetch_book,('Polymarket',pair['tokens'][0],pair['condition'])),
          'polyB':(fetch_book,('Polymarket',pair['tokens'][1],pair['condition']))}
    begin=now()
    clock=time.monotonic_ns()
    replies,received,errors={},{},{}
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        tasks={name:pool.submit(timed,*args) for name,args in jobs.items()}
        for name,task in tasks.items():
            try:replies[name],received[name]=task.result()
            except ERRORS as exc:errors[name]=type(exc).__name__
    event=replies.get('score',{})
    matches=match_contracts(replies.get('event',{}).get('markets',[]),[event])
    fields=('ticker','event','gameId','slug','condition','tokens','names','exchange')
    verified=len(matches)==1 and all(matches[0].get(x)==pair.get(x) for x in fields)
    books=[replies.get(x) for x in ('kalshi','polyA','polyB')]
    for book in books:
        if book:
            book['levels']=[[[str(price),str(qty)] for price,qty in side] for side in book['levels']]
    known=now()
    elapsed=round((time.monotonic_ns()-clock)/1e6)
    row=dict(startMs=begin,knownMs=known,clockErrorMs=abs(known-begin-elapsed),errors=errors,
             sameGame=verified,state=phase(event),score=event.get('score') if verified else None,
             period=event.get('period') if verified else None,scoreReceivedMs=received.get('score'),
             eventUpdatedAt=event.get('updatedAt'),scheduled=event.get('startTime'),
             receivedMs=received,books=books,venue=availability(replies.get('exchange',{}),pair['exchange']))
    row['status']=quality(row)
    return row


def write_line(stream,row):
    stream.write(json.dumps(row,separators=(',',':'),allow_nan=False)+'\n')
    stream.flush()


def score_message(pair,msg,received):
    """Keep side labels as sent. Scoreboard home need not be the first book outcome."""
    if not isinstance(msg,dict) or msg.get('slug')!=pair['slug']:return None
    if msg.get('gameId') is not None and str(msg['gameId'])!=str(pair.get('gameId')):return None
    state=msg.get('liveState') or {}
    if state.get('sport')!='tennis' and 'tennis' not in str(msg.get('leagueAbbreviation','')).lower():return None
    tennis=state.get('tennis') or {}
    return dict(receivedMs=received,slug=msg['slug'],gameId=msg.get('gameId'),
                state=phase(msg),period=msg.get('period'),score=msg.get('score'),
                points=[tennis.get('homePoints'),tennis.get('awayPoints')],
                serving=tennis.get('serving'),tiebreak=tennis.get('tiebreak'),
                status=msg.get('status'),home=msg.get('homeTeam'),away=msg.get('awayTeam'))


def listen(socket,pair,stop,out):
    while not stop.is_set():
        try:raw=socket.recv(timeout=1)
        except TimeoutError:continue
        received=now()
        if raw=='ping':
            socket.send('pong')
            continue
        message=score_message(pair,json.loads(raw),received)
        if message:write_line(out,message)


def score_feed(folder,pair,stop):
    from websockets.sync.client import connect
    from websockets.exceptions import WebSocketException
    with (folder/'scores.jsonl').open('x') as out:
        while not stop.is_set():
            try:
                with connect('wss://sports-api.polymarket.com/ws',open_timeout=6,close_timeout=1) as socket:
                    listen(socket,pair,stop,out)
            except (*ERRORS,WebSocketException) as exc:
                write_line(out,dict(receivedMs=now(),error=type(exc).__name__))
                stop.wait(3)


def record(pair,rounds,interval,root=SESSIONS,feed=None):
    clock=feed_clock(pair,feed) if feed is not None else None
    start=now()
    t0=time.monotonic()
    folder=root/(str(start)+'-'+uuid4().hex[:8])
    folder.mkdir(parents=True)
    meta={k:pair.get(k) for k in ('ticker','event','gameId','slug','names','tokens','condition','title','start')}
    meta.update(mode='public',startMs=start,intervalMs=interval*1000,rounds=rounds,
                terms=settlement(pair.get('kalshiRules'),pair.get('polyRules')))
    (folder/'meta.json').write_text(json.dumps(meta,indent=2))
    print(folder,pair['title'],flush=True)
    stop=Event()
    workers=[Thread(target=score_feed,args=(folder,pair,stop))]
    if feed is not None:
        workers.append(Thread(target=record_video,args=(folder,stop,(start,t0),clock,feed['source'])))
    for worker in workers:worker.start()
    try:
        with (folder/'books.jsonl').open('x') as out:
            target=t0
            for i in range(rounds):
                time.sleep(max(0,target-time.monotonic()))
                target=time.monotonic()+interval
                r=poll(pair)
                r['clockErrorMs']=max(r['clockErrorMs'],abs(now()-start-round(1000*(time.monotonic()-t0))))
                r['status']=quality(r)
                write_line(out,r)
                print(i+1,r['state'],r['score'],r['status'],r['knownMs']-r['startMs'],'ms',flush=True)
                if r['status'] in ('Ended','Identity mismatch'):break
    finally:
        stop.set()
        for worker in workers:worker.join()
    return folder


def current():
    return [p for p in discover() if p.get('live') and p.get('score')
            and abs(timestamp(p['start'])-time.time())<12*3600]


def choose(pairs):
    for item in pairs:
        try:fresh=identify(item['event'],item['slug'])
        except ERRORS:continue
        if fresh.get('live') and fresh.get('score'):return fresh
    return None


def demo(root=SESSIONS,pace=True):
    """Use a separate session and deliberately fictional books for the local reel."""
    start,t0=now(),time.monotonic()
    folder=root/(str(start)+'-'+uuid4().hex[:8])
    folder.mkdir(parents=True)
    meta=dict(mode='demo',title='Local test reel',names=['Side A','Side B'],intervalMs=500,
              startMs=start,slug='test-reel',terms='Synthetic books',paced=pace)
    (folder/'meta.json').write_text(json.dumps(meta,indent=2))
    stop=Event()
    video=Thread(target=record_video,args=(folder,stop,(start,t0),(start,0),None,pace))
    video.start()
    if not pace:
        video.join()
        limit=duration(folder)
    try:
        with (folder/'books.jsonl').open('x') as out:
            i=0
            while True:
                if pace:
                    time.sleep(max(0,t0+i*.5-time.monotonic()))
                    if not video.is_alive():break
                elif i*500>=limit:break
                instant=now() if pace else start+i*500
                bid=48+(i//4)%4
                books=[]
                for venue,price in [('Kalshi',bid),('Polymarket',bid+1),('Polymarket',97-bid)]:
                    books.append(dict(venue=venue,received=instant,source=instant,
                                      levels=[[[str(price/100),'10']],[[str((price+2)/100),'10']]]))
                write_line(out,dict(startMs=instant,knownMs=instant,status='Test only',books=books,
                                    state='Rehearsal',score=None,period=None,scoreReceivedMs=None))
                i+=1
    finally:
        stop.set()
        video.join()
    details=json.loads((folder/'video.json').read_text())
    if details.get('error'):raise ValueError(details['error'])
    print(folder,details['frames'],'frames and',i,'synthetic snapshots',flush=True)
    return folder


def duration(folder):
    meta=json.loads((folder/'video.json').read_text())
    return 1000*meta['frames']/meta['fps'] if meta.get('fps') else 0


def lines(path):
    """A running or interrupted recorder may have one unfinished last line."""
    if not path.exists():return
    with path.open() as stream:
        for line in stream:
            if line.endswith('\n'):yield json.loads(line)


def latest(rows,instant,key,ttl):
    i=bisect_right(rows,instant,key=lambda x:x[key])-1
    if i<0 or instant-rows[i][key]>ttl or rows[i].get('error'):return None
    return rows[i]


def score_mismatch(row,wire):
    return bool(wire and row.get('score') and wire.get('score') and
                (str(row['score']).replace(' ','')!=str(wire['score']).replace(' ','')
                 or (row.get('period') and wire.get('period') and row['period']!=wire['period'])))


def linked(mode,row,wire,motion):
    return bool(mode=='public' and row['status']=='Ready' and row['sameGame'] and motion
                and wire and wire['state']=='Live' and wire.get('score')
                and not score_mismatch(row,wire)
                and (wire.get('status') or 'inprogress').lower()=='inprogress')


def quote(book):
    if not book:return None
    bid,ask=(side[0] if side else (None,None) for side in book['levels'])
    result=dict(received=book['received'],source=book.get('source'))
    for label,side in [('bid',bid),('ask',ask)]:
        result[label]=float(side[0]) if side[0] is not None else None
        result[label+'Size']=float(side[1]) if side[1] is not None else None
    return result


def subsequent_bids(rows,interval):
    # First complete request starting 5–7 seconds after the initial response.
    # Missing quotes, slow responses and rejected rows break continuity.
    for i,r in enumerate(rows):
        if r['status']!='Ready':continue
        prev=r['startMs']
        for j in range(i+1,len(rows)):
            later=rows[j]
            gap=later['startMs']-prev
            age=later['startMs']-r['knownMs']
            if later['status']!='Ready' or not 0<gap<=interval+1000 or age>7000:break
            if age>=5000:
                r['laterBid']=later['quotes'][0]['bid']
                r['laterSize']=later['quotes'][0]['bidSize']
                r['laterMs']=later['knownMs']
                break
            prev=later['startMs']


def summarize(folder):
    """Build an offline as-of view, never borrowing inputs from a different session."""
    info=json.loads((folder/'meta.json').read_text())
    video=folder/'video.json'
    details=json.loads(video.read_text()) if video.exists() else {}
    movie=folder/'court.mp4'
    frame_log=folder/'frames.jsonl'
    verified=bool(details.get('sha256') and movie.exists() and digest(movie)==details['sha256']
                  and info['mode']==details.get('mode') and frame_log.exists()
                  and details.get('sessionId')==folder.name and digest(frame_log)==details.get('frameHash'))
    samples=[]
    if verified:
        samples=[f for f in lines(frame_log) if 'availableMs' in f]
    points=list(lines(folder/'scores.jsonl'))
    for seq,key in [(samples,'availableMs'),(points,'receivedMs')]:
        if any(b[key]<a[key] for a,b in zip(seq,seq[1:])):seq.clear()
    rows=[]
    for r in lines(folder/'books.jsonl'):
        start=r['startMs']
        frame=latest(samples,start,'availableMs',2000)
        # A later stream interruption must not erase already observed frames.
        continuous=not details.get('error') or start<=details.get('lastReceivedMs',0)
        motion=motion_at(frame,start) if details.get('clock')=='source' and continuous else None
        wire=latest(points,start,'receivedMs',10000)
        if wire and (wire.get('slug')!=info['slug'] or
                     wire.get('gameId') is not None and str(wire['gameId'])!=str(info.get('gameId'))):
            wire=None
        row={key:r.get(key) for key in ('startMs','knownMs','status','state','period','score',
                                         'scoreReceivedMs','eventUpdatedAt','errors','venue','clockErrorMs')}
        row.update(wire=wire,motion=motion,linked=linked(info['mode'],r,wire,motion),
                   scoreMismatch=score_mismatch(r,wire),
                   frame=frame['frame'] if frame else None,quotes=list(map(quote,r['books'])),laterBid=None)
        rows.append(row)
    if info['mode']=='public':subsequent_bids(rows,info['intervalMs'])
    return dict(info,id=folder.name,frames=details.get('frames',0),fps=details.get('fps'),
                video='sessions/'+folder.name+'/court.mp4' if verified else None,
                videoError=details.get('error') or ('Check video digest' if details and not verified else None),
                withMotion=sum(bool(r['motion']) for r in rows),linked=sum(r['linked'] for r in rows),
                scoreEvents=sum('error' not in e for e in points),rows=rows)


def feedback(session):
    rows=session['rows']
    ready=sum(r['status']=='Ready' for r in rows)
    followed=sum(r['laterBid'] is not None for r in rows)
    linked=sum(bool(r['linked']) for r in rows)
    if session['mode']!='public':
        action='Review motion timing only. Prices are synthetic.'
    elif not ready:action='Review rejected quote timestamps and depth before modeling an exit.'
    elif not followed:action='Collect uninterrupted quotes through the exit interval.'
    elif not linked:action='Keep this market-only until synchronized video and score coverage are verified.'
    else:action='Check aligned observations against later bids on separate fixtures.'
    return dict(observed=len(rows),ready=ready,followed=followed,linked=linked,next=action)


def review_capture(folder):
    result=feedback(summarize(folder))
    (folder/'review.json').write_text(json.dumps(result,indent=2))
    print(result)


def sessions(root=SESSIONS):
    captures=[]
    for folder in sorted(root.glob('*'),reverse=True):
        if not (folder/'meta.json').is_file() or not (folder/'books.jsonl').is_file():continue
        item=summarize(folder)
        item['review']=feedback(item)
        if item['rows']:captures.append(item)
    return captures


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--list',action='store_true',help='Show live fixtures reporting a score')
    source.add_argument('--auto',action='store_true',help='Record the first live fixture by Kalshi volume')
    source.add_argument('--match',nargs=2,metavar=('EVENT','SLUG'))
    source.add_argument('--demo',action='store_true',help='Run the local reel with test prices')
    parser.add_argument('--feed',type=Path,help='Optional identified live video configuration for --match')
    parser.add_argument('--rounds',type=int,default=12)
    parser.add_argument('--interval',type=int,default=3,help='Seconds between polls')
    args=parser.parse_args()
    if args.feed and not args.match:parser.error('An identified feed requires --match')
    if args.demo:
        review_capture(demo())
        return
    if not 1<=args.rounds<=3600 or not 2<=args.interval<=300:
        parser.error('Choose 1–3600 rounds and a 2–300 second interval')
    if args.match:
        pair=identify(*args.match)
    else:
        pairs=current()
        if not pairs:parser.error('No live match with a reported score found')
        if args.list:
            for p in pairs:print(p['title'],p['score'],p['event'],p['slug'])
            return
        pair=choose(pairs)
        if not pair:parser.error('No fixture still live on refresh')
    feed=json.loads(args.feed.read_text()) if args.feed else None
    review_capture(record(pair,args.rounds,args.interval,feed=feed))


if __name__=='__main__':main()
