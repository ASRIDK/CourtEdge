"""CourtEdge paper research. Record full Kalshi tennis bid ladders and reconcile with public prints."""
import argparse
import base64
from contextlib import nullcontext
from decimal import Decimal
import gzip
import hashlib
from itertools import chain
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time
from uuid import uuid4

from database import ROOT
from lab_data import TOURS, FETCH_ERRORS, fee
from markets import K, get, now, read_tape

DEPTH=ROOT/'data/depth'
STATE=ROOT/'output/lab/state.json'


def excluded():
    if not STATE.exists():return set()
    state=json.loads(STATE.read_text())
    return set((state.get('active') or {}).get('fixed',{}))


def validate(ticker,blocked):
    if not re.fullmatch(r'KX(?:ATP|WTA)CHALLENGERMATCH-[A-Z0-9-]+-[A-Z0-9]+',ticker):
        raise ValueError('Expected a Challenger match ticker')
    if ticker.rsplit('-',1)[0] in blocked:
        raise ValueError('Reserved for a separate experiment')


def units(value,scale):
    x=Decimal(str(value))*scale
    if not x.is_finite() or x!=int(x):raise ValueError('Unexpected market precision')
    return int(x)


def ladder(levels):
    result={}
    for p,q in levels:
        px,qty=units(p,10000),units(q,100)
        if not 0<px<10000 or qty<=0 or px in result:raise ValueError('Invalid depth')
        result[px]=qty
    return result


def encode(yes,no):
    if yes and no and max(yes)+max(no)>=10000:raise ValueError('Crossed book')
    return tuple([[p,side[p]] for p in sorted(side,reverse=True)] for side in (yes,no))


def decode(payload):
    raw=payload['orderbook_fp']
    return encode(*(ladder(raw[key] or []) for key in ('yes_dollars','no_dollars')))


def sample(ticker):
    start=now()
    mono=time.monotonic_ns()
    row=dict(startMs=start,sourceMs=None)
    try:
        reply=get(K+'markets/'+ticker+'/orderbook')
        received=now()
        elapsed=(time.monotonic_ns()-mono)/1e6
        if not 0<=received-start<=2000 or abs(received-start-elapsed)>100:
            row['gap']='Uncertain timing'
        else:
            row['yes'],row['no']=decode(reply)
    except FETCH_ERRORS as exc:
        received=now()
        row['gap']=type(exc).__name__
    row['receivedMs']=received
    return row


def select(ticker=None,minimum=1):
    locked=excluded()
    if ticker:
        validate(ticker,locked)
        m=get(K+'markets/'+ticker)['market']
        if m['ticker']!=ticker or m['status']!='active':raise ValueError('No matching open market')
        return m
    candidates=[]
    for tour in TOURS:
        for m in get(K+'markets',series_ticker=tour,status='open',limit=200)['markets']:
            if m['event_ticker'] in locked or m['status']!='active':continue
            validate(m['ticker'],locked)
            bid,ask=(Decimal(m[k] or 0) for k in ('yes_bid_dollars','yes_ask_dollars'))
            if 0<bid<ask<1 and (ask-bid)*100>=minimum:
                candidates.append(m)
    if not candidates:return None
    # Prefer recent activity over lifetime volume. An active contract does not certify play.
    most=None
    for m in sorted(candidates,key=lambda x:-Decimal(x['volume_fp']))[:8]:
        r=get(K+'markets/trades',ticker=m['ticker'],min_ts=now()//1000-180,limit=20,is_block_trade='false')
        n=len(r['trades'])
        if n>0 and (not most or n>most[0]):most=n,m
        if n==20:break
    return most[1] if most else None


def discover_active():
    for delay in (1,3,0):
        try:return select(minimum=2) or select()
        except (OSError,subprocess.SubprocessError) as exc:
            if not delay:raise
            if delay==3 and isinstance(exc,subprocess.CalledProcessError) and exc.returncode in (6,7):
                # The calendar job can start before networking returns on wake.
                delay=15
            time.sleep(delay)


def seal(path,meta,rows):
    if path.exists():raise FileExistsError(path)
    end=rows[-1]['receivedMs']//1000+1
    payload=dict(meta,rows=rows,trades=[],tapeError=None)
    try:
        payload['trades']=read_tape(meta['ticker'],meta['startMs']//1000,end)
    except FETCH_ERRORS as exc:payload['tapeError']=type(exc).__name__
    payload['tapeReceivedMs']=now()
    with path.open('xb') as f:
        f.write(gzip.compress(json.dumps(payload,separators=(',',':'),allow_nan=False).encode(),mtime=0))
    return payload


def snapshots(ticker,seconds):
    start=target=time.monotonic()
    origin=now()
    while target<start+seconds:
        time.sleep(max(0,target-time.monotonic()))
        if time.monotonic()>=start+seconds or not 0<=now()-origin<seconds*1000:break
        tick=time.monotonic()
        row=sample(ticker)
        if abs(now()-origin-1000*(time.monotonic()-start))>250:row['gap']='Clock discontinuity'
        yield row
        target=max(tick+(3 if 'gap' in row else 1),time.monotonic())


class Stream:
    """Reconstruct a single subscription, invalidating both sides on any sequence gap."""
    def __init__(self,ticker):
        self.ticker=ticker
        self.seq=None

    def consume(self,msg,received):
        kind=msg['type']
        if kind in ('subscribed','ok'):return None
        previous=self.seq
        self.seq=None
        if kind not in ('orderbook_snapshot','orderbook_delta'):raise ValueError('Stream error')
        body=msg['msg']
        if body['market_ticker']!=self.ticker:raise ValueError('Wrong ticker')
        if kind=='orderbook_snapshot':
            self.sides={k:ladder(body[k+'_dollars_fp'] or []) for k in ('yes','no')}
            self.sid=msg['sid']
        else:
            if previous is None or self.sid!=msg['sid'] or msg['seq']!=previous+1:
                raise ValueError('Sequence gap')
            side=self.sides[body['side']]
            px=units(body['price_dollars'],10000)
            qty=side.get(px,0)+units(body['delta_fp'],100)
            if not 0<px<10000 or qty<0:raise ValueError('Invalid update')
            if qty:side[px]=qty
            else:side.pop(px,None)
        yes,no=encode(self.sides['yes'],self.sides['no'])
        self.seq=msg['seq']
        return dict(yes=yes,no=no,receivedMs=received,sourceMs=body.get('ts_ms',msg.get('sending_ts_ms')),
                    sendingMs=msg.get('sending_ts_ms'),seq=self.seq,sid=self.sid,kind=kind)


def auth(key_id,key,stamp):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding,rsa,ed25519
    payload=f'{stamp}GET/trade-api/ws/v2'.encode()
    if isinstance(key,ed25519.Ed25519PrivateKey):sig=key.sign(payload)
    elif isinstance(key,rsa.RSAPrivateKey):
        scheme=padding.PSS(mgf=padding.MGF1(hashes.SHA256()),salt_length=padding.PSS.DIGEST_LENGTH)
        sig=key.sign(payload,scheme,hashes.SHA256())
    else:raise ValueError('Unsupported signing key')
    return {'KALSHI-ACCESS-KEY':key_id,'KALSHI-ACCESS-TIMESTAMP':str(stamp),
            'KALSHI-ACCESS-SIGNATURE':base64.b64encode(sig).decode('ascii')}


def config():
    return Path.home()/'.config'/'courtedge'


def marker():
    return config()/'verified-stream'


def credentials():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    key_id=os.environ.get('KALSHI_API_KEY_ID')
    key_path=os.environ.get('KALSHI_PRIVATE_KEY_PATH')
    if key_id is not None or key_path is not None:
        if not (key_path and key_id):raise ValueError('Both Key ID and private key path are required')
        path=Path(key_path).expanduser()
    else:
        folder=Path.home()/'Downloads'
        path=folder/'EdgeCourt.txt'
        ids=[config()/'EdgeCourt.id',folder/'EdgeCourt.id',folder/'EdgeCourt.id.txt']
        source=next((x for x in ids if x.is_file() and not x.is_symlink()),None)
        if not source or source.stat().st_size>64:raise ValueError('Missing or invalid Key ID file')
        key_id=source.read_text().strip()
    if not re.fullmatch(r'[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}',key_id):
        raise ValueError('Invalid Kalshi Key ID format')
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
    with os.fdopen(os.open(path,flags),'rb') as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_size>16384:
            raise ValueError('Expected an owned, local PEM key')
        key=load_pem_private_key(f.read(),password=None)
    return key_id,key


def fingerprint():
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    identity,key=credentials()
    public=key.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(identity.encode()+public).hexdigest()


def stream_ready():
    try:
        path=marker()
        return path.is_file() and not path.is_symlink() and path.read_text().strip()==fingerprint()
    except (OSError,ValueError,TypeError):
        return False


def disable_stream():
    marker().unlink(missing_ok=True)


def connected(ticker,seconds):
    """Retry transient setup faults only, never rejected credentials or a broken tape."""
    origin=now()
    for delay in (1,3,0):
        remaining=seconds-(now()-origin)/1000
        if not 0<remaining<=seconds:raise InterruptedError('Recording window elapsed')
        stream=streaming(ticker,remaining)
        first=next(stream,None)
        if first and 'gap' not in first:
            yield first
            yield from stream
            return
        reason=first['gap'] if first else 'TimeoutError'
        if reason not in ('TimeoutError','ConnectionError','OSError','Handshake HTTP 502','Handshake HTTP 503','Handshake HTTP 504') or not delay:
            raise ValueError('Stream unavailable · '+reason)
        time.sleep(delay)


def check_link(ticker,enable=False):
    validate(ticker,excluded())
    verified=fingerprint()
    for row in connected(ticker,12):
        if row.get('kind')!='orderbook_snapshot':continue
        if verified!=fingerprint():raise ValueError('Key changed during connection check')
        if enable:
            config().mkdir(parents=True,mode=0o700,exist_ok=True)
            tmp=config()/('stream-'+uuid4().hex)
            with tmp.open('x') as out:out.write(verified+'\n')
            tmp.replace(marker())
        return row
    raise ValueError('No verified snapshot received')


def clock_bounds(sent,received,server):
    """First snapshot was sent between subscription and receipt. Allow 5 ms drift."""
    if not isinstance(server,int) or not 0<=received-sent<=1000:return None
    bounds=server-received-5,server-sent+5
    return bounds if max(map(abs,bounds))<=2000 else None


def align(row,bounds):
    local=row['localReceivedMs']=row['receivedMs']
    if bounds is not None:
        row['clockLowerMs'],row['clockUpperMs']=bounds
        # Delay simulated eligibility to the latest plausible receipt on the trade clock.
        row['receivedMs']=local+bounds[1]
    sent=row.get('sendingMs')
    source=row.get('sourceMs')
    if bounds is None or any(not isinstance(t,int) or not 0<=row['receivedMs']-t<=2000 for t in (source,sent)):
        row['gap']='Uncertain source time'


def receive_frame(stream,raw,arrival,origin,bounds):
    received,monotonic=arrival
    sent,baseline=origin
    row=stream.consume(json.loads(raw),received)
    if row is None:return None
    if bounds is None and row['kind']=='orderbook_snapshot':
        bounds=clock_bounds(sent,received,row['sendingMs'])
    align(row,bounds)
    if abs(received-sent-1000*(monotonic-baseline))>5:row['gap']='Clock discontinuity'
    return row


def streaming(ticker,seconds):
    from websockets.sync.client import connect
    from websockets.exceptions import WebSocketException,InvalidStatus
    validate(ticker,excluded())
    key_id,key=credentials()
    until=time.monotonic()+seconds
    opened=now()
    delay=1
    while time.monotonic()<until and 0<=now()-opened<seconds*1000:
        stream=Stream(ticker)
        try:
            with connect('wss://external-api-ws.kalshi.com/trade-api/ws/v2',
                         additional_headers=auth(key_id,key,now()),open_timeout=6,close_timeout=1) as socket:
                origin=(now(),time.monotonic())
                bounds=None
                socket.send(json.dumps(dict(id=1,cmd='subscribe',
                    params=dict(channels=['orderbook_delta'],market_tickers=[ticker]))))
                while time.monotonic()<until and 0<=now()-opened<seconds*1000:
                    try:raw=socket.recv(timeout=max(.01,min(10 if stream.seq is None else seconds,until-time.monotonic())))
                    except TimeoutError:return
                    row=receive_frame(stream,raw,(now(),time.monotonic()),origin,bounds)
                    if row is not None:
                        if bounds is None and 'clockUpperMs' in row:
                            bounds=(row['clockLowerMs'],row['clockUpperMs'])
                        yield row
                        # A clock step invalidates this subscription's offset.
                        # Keep the gap and require a new snapshot before reuse.
                        if row.get('gap')=='Clock discontinuity' or bounds is None:
                            break
                        delay=1
            time.sleep(max(0,min(delay,until-time.monotonic())))
            delay=min(delay*2,30)
        except InvalidStatus as exc:
            yield dict(receivedMs=now(),gap='Handshake HTTP '+str(exc.response.status_code))
            return
        except (WebSocketException,OSError,*FETCH_ERRORS) as exc:
            yield dict(receivedMs=now(),gap=type(exc).__name__)
            time.sleep(max(0,min(delay,until-time.monotonic())))
            delay=min(delay*2,30)


def annotate(rows,report,history=None,observer=None):
    import fill_risk as risk
    row=rows[-1]
    signal=history.append(row) if history is not None else risk.live_input(rows,len(rows)-1)
    if signal and risk.features(signal):
        row['forecast']=risk.forecast(report['models'],signal)
        row['forecastMs']=now()+row.get('clockUpperMs',0)
    else:signal=None
    if observer:observer.update(row,signal)


def in_window(row,start,duration):
    # The exchange clock bound can be ahead of local time. Sleep may stop
    # the monotonic timer, so enforce the requested window on local time too.
    return 0<=row.get('localReceivedMs',row['receivedMs'])-start<duration


def record(market,seconds,mode='rest',root=DEPTH):
    import fill_risk as risk
    ticker=market['ticker']
    validate(ticker,excluded())
    tour=ticker.split('-')[0]
    maker=fee(get(K+'series/'+tour)['series'])
    model_path=risk.OUT/'history.json'
    model=json.loads(model_path.read_text()) if model_path.exists() else None
    meta=dict(ticker=ticker,title=market['title'],makerBps=maker,mode=mode,startMs=now(),durationMs=seconds*1000,
              modelTime=model['timestamp'] if model else None,models=model['models'] if model else None)
    root.mkdir(exist_ok=True,parents=True)
    base=root/(str(meta['startMs'])+'-'+uuid4().hex[:8])
    print(ticker,market['title'],mode,seconds,'seconds',flush=True)
    rows=[]
    history=risk.BookHistory()
    source=connected if mode=='stream' else snapshots
    sequence=source(ticker,seconds)
    first=next(sequence,None)
    if first is None:raise ValueError('No observations')
    if not in_window(first,meta['startMs'],meta['durationMs']):
        raise InterruptedError('Recording window elapsed before first book')
    if mode=='stream' and first.get('gap'):
        raise ValueError('No initial stream snapshot · '+first['gap'])
    shadow=nullcontext()
    comparison=model.get('flowComparison') if model else None
    if mode=='stream' and comparison and seconds>=125 and all(
            comparison[k]['models'].get(mode_name) for k in ('flow','quotes') for mode_name in risk.SCENARIOS):
        from live_flow import Observer
        meta['flowModels']={k:comparison[k]['models'] for k in ('flow','quotes')}
        shadow=Observer(ticker,meta['startMs'],comparison)
        meta['flowStats']=shadow.stats
    with shadow as study,base.with_suffix('.partial').open('x') as out:
        print(json.dumps(meta),file=out,flush=True)
        for row in chain((first,),sequence):
            if not in_window(row,meta['startMs'],meta['durationMs']):
                elapsed=row.get('localReceivedMs',row['receivedMs'])-meta['startMs']
                if elapsed<0 or elapsed>meta['durationMs']+2500:meta['interrupted']=True
                break
            rows.append(row)
            if model:
                remaining=meta['startMs']+meta['durationMs']-row.get('localReceivedMs',row['receivedMs'])
                annotate(rows,model,history,study if remaining>=63000 else None)
            print(json.dumps(row,separators=(',',':')),file=out,flush=True)
            if len(rows)%(2000 if mode=='stream' else 30)==0:print(len(rows),'samples',flush=True)
            if len(rows)>=25000:break
    if hasattr(sequence,'close'):sequence.close()
    elapsed=now()-meta['startMs']
    if elapsed<0 or elapsed>meta['durationMs']+2500:meta['interrupted']=True
    # Let recently reported prints reach the REST tape before the retrospective label pass.
    time.sleep(5)
    path=base.with_suffix('.json.gz')
    data=seal(path,meta,rows)
    base.with_suffix('.partial').unlink()
    print(path,len(rows),'samples',sum('gap' in r for r in rows),'gaps',len(data['trades']),'prints',data['tapeError'])
    return path


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ticker')
    parser.add_argument('--seconds',type=int,default=120)
    parser.add_argument('--stream',action='store_true',help='Use signed Kalshi order book updates')
    parser.add_argument('--check-stream',action='store_true',help='Verify one signed order book snapshot')
    parser.add_argument('--enable-stream',action='store_true',help='Verify first, then prefer streaming in future research cycles')
    parser.add_argument('--minimum',type=int,default=1,help='Minimum spread in cents at automated discovery')
    parser.add_argument('--disable-stream',action='store_true',help='Return the scheduler to public snapshots')
    args=parser.parse_args()
    if args.disable_stream:
        disable_stream()
        print('Scheduled capture will use public snapshots')
        raise SystemExit
    if not 5<=args.seconds<=900:parser.error('Duration must be between 5 and 900 seconds')
    market=select(args.ticker,args.minimum)
    if not market and (args.check_stream or args.enable_stream):
        for tour in TOURS:
            market=next((m for m in get(K+'markets',series_ticker=tour,status='open',limit=200)['markets']
                         if m['status']=='active' and m['event_ticker'] not in excluded()),None)
            if market:break
        if not market:parser.error('No open Challenger market outside the reserved batch')
    if args.check_stream or args.enable_stream:
        try:row=check_link(market['ticker'],enable=args.enable_stream)
        except (ValueError,OSError) as exc:parser.error(str(exc))
        print('Verified snapshot',market['ticker'],'sequence',row['seq'],'levels',len(row['yes']),len(row['no']),
              'clock bounds (ms)',row['clockLowerMs'],row['clockUpperMs'])
        if args.enable_stream:print('Verified stream enabled for future captures')
    elif market:record(market,args.seconds,'stream' if args.stream else 'rest')
    else:print('No eligible market with public trades in the last three minutes.')
