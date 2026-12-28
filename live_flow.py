"""Time-check a separate, public trade feed for paired forecasts during streaming."""
from concurrent.futures import ThreadPoolExecutor
import math
from statistics import mean
import time

import fill_risk as risk
from lab_data import FETCH_ERRORS
from markets import now, read_tape


def volumes(trades, t, bid, ask):
    bids = asks = total = 0
    for us, price, qty, taker, _ in trades:
        if not (t-60000)*1000 <= us < (t-5000)*1000:
            continue
        total += qty
        if taker == 'no' and price <= bid:
            bids += qty
        if taker == 'yes' and price >= ask:
            asks += qty
    return [bids/100, asks/100, total/100]


def download(ticker, t):
    end = t//1000
    start = end-61
    requested = now()
    before = time.monotonic()
    rows = read_tape(ticker, start, end)
    arrival = now()
    if abs(arrival-requested-1000*(time.monotonic()-before)) > 5:
        return None
    return dict(start=start, end=end, requestMs=requested, arrivalMs=arrival, trades=rows)


def available(row, tape):
    if not tape or 'gap' in row or 'clockLowerMs' not in row:
        return False
    t = row['receivedMs']
    return (tape['start']*1000 <= t-60000 and tape['end']*1000 >= t-5000
            and tape['requestMs']+row['clockLowerMs'] >= t-5000
            and tape['requestMs'] <= tape['arrivalMs'] <= row['localReceivedMs'])


class Observer:
    """Keep downloads off the socket thread. A response can inform only a later book."""
    def __init__(self, ticker, start, comparison):
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.ticker = ticker
        self.models = comparison
        self.pending = self.tape = None
        self.next_request = start+55000
        self.next_score = start+60000
        self.stats = dict(requests=0, failed=0, forecasts=0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.worker.shutdown(wait=True, cancel_futures=True)
        if self.pending is not None:
            if self.pending.cancelled():
                self.stats['failed'] += 1
            else:
                self.finish()

    def finish(self):
        if self.pending is not None and self.pending.done():
            try:
                self.tape = self.pending.result()
            except (*FETCH_ERRORS, OSError):
                self.tape = None
            self.pending = None
            if self.tape is None:
                self.stats['failed'] += 1

    def update(self, row, signal):
        local = row.get('localReceivedMs')
        if local is None or 'gap' in row or 'clockUpperMs' not in row:
            return
        self.finish()
        if signal and row['receivedMs'] >= self.next_score and available(row,self.tape):
            batch = self.tape
            values = volumes(batch['trades'],row['receivedMs'],signal['bid'],signal['ask'])
            quotes = risk.forecast(self.models['quotes']['models'],signal)
            extra = risk.forecast(self.models['flow']['models'],dict(signal,flow=values))
            decision = now()+row['clockUpperMs']
            if 0 <= decision-row['receivedMs'] <= 100:
                times = {key:value for key,value in batch.items() if key != 'trades'}
                row['flowStudy'] = dict(times,flow=values,quotes=quotes,augmented=extra,decisionMs=decision)
                self.next_score = decision+10000
                self.stats['forecasts'] += 1
        if self.pending is None and local >= self.next_request and row['receivedMs'] >= self.next_score-5000:
            self.pending = self.worker.submit(download,self.ticker,row['receivedMs'])
            self.next_request = local+5000
            self.stats['requests'] += 1


def audit(m, replay):
    """Label the saved forecasts only. Late prints are reported, never substituted."""
    entries = [(i,r,r['flowStudy']) for i,r in enumerate(m['rows']) if 'flowStudy' in r]
    if not entries and 'flowStats' not in m:
        return None
    result = dict(m.get('flowStats',{}), forecasts=len(entries), changed=None)
    if not m.get('tapeError'):
        result['changed'] = sum(f['flow'] != volumes(m['trades'],r['receivedMs'],*risk.quote(r))
                                for _,r,f in entries)
    for mode in risk.SCENARIOS:
        losses = {'quotes':[], 'augmented':[]}
        for i,row,f in entries:
            decision = f['decisionMs']
            if not available(row,f) or not 0 <= decision-row['receivedMs'] <= 100:
                continue
            x = replay(m,i,stress=mode=='stress',decision=decision)
            if x['net'] is None:
                continue
            outcome = {'No fill':'none','Stale entry':'none','Paired':'paired','Exposed':'exposed'}[x['status']]
            for key, values in losses.items():
                values.append(-math.log(max(f[key][mode]['prob'][outcome],1e-12)))
        n = len(losses['quotes'])
        result[mode] = dict(n=n,unknown=len(entries)-n,
                            **{k:mean(values) if n else None for k,values in losses.items()})
    return result
