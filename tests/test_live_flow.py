import unittest
from unittest.mock import patch
from concurrent.futures import Future
import gzip
import json
from pathlib import Path
import tempfile
import depth_feed as feed
import live_flow as flow
import depth_replay as replay


def book(t):
    return dict(localReceivedMs=t-100,receivedMs=t,clockLowerMs=-20,clockUpperMs=100,
                yes=[[4200,5000]],no=[[5500,5000]],sourceMs=t-200)


def forecast(paired):
    side=dict(prob=dict(none=.1,paired=paired,exposed=.9-paired),expectedNet=-.2)
    return dict(regular=side,stress=side,eligible=False)


class FlowTests(unittest.TestCase):
    def test_record_and_read_back_both_forecasts_before_outcomes(self):
        ticker='KXATPCHALLENGERMATCH-26DEC17TEST-ABC'
        model={'timestamp':'fixture','models':{},'flowComparison':{
            k:dict(models={'regular':True,'stress':True}) for k in ('quotes','flow')}}
        prints=[[59500000,4200,5000,'no','prior']]
        clock=[0]
        def updates(*args):
            for t in range(1000,129000,1000):
                clock[0]=t-100
                yield book(t)
        def complete(fn,*args):
            future=Future()
            future.set_result(fn(*args))
            return future
        with tempfile.TemporaryDirectory() as td,patch.object(flow.risk,'OUT',Path(td)), \
                patch.object(feed,'connected',side_effect=updates), \
                patch.object(feed,'get',return_value={'series':{'fee_type':'quadratic','fee_multiplier':1}}), \
                patch.object(feed,'now',side_effect=lambda:clock[0]),patch.object(flow,'now',side_effect=lambda:clock[0]), \
                patch.object(flow.ThreadPoolExecutor,'submit',side_effect=complete),patch('time.sleep'), \
                patch.object(flow.risk,'forecast',return_value=forecast(.3)), \
                patch.object(flow,'read_tape',return_value=prints),patch.object(feed,'read_tape',return_value=prints):
            (Path(td)/'history.json').write_text(json.dumps(model))
            path=feed.record(dict(title='Test',ticker=ticker),130,'stream',Path(td))
            data=json.loads(gzip.decompress(path.read_bytes()))
        self.assertEqual(data['flowStats']['forecasts'],1)
        saved=next(r for r in data['rows'] if 'flowStudy' in r)
        self.assertLess(saved['flowStudy']['arrivalMs'],saved['localReceivedMs'])
        self.assertEqual(saved['flowStudy']['flow'],[0,0,0])
        self.assertEqual(replay.review(data)['liveFlow']['regular']['n'],1)
        self.assertEqual(replay.review(data)['liveFlow']['changed'],0)

    def test_exact_window_and_price_conventions(self):
        trades=[[39999999,4100,100,'no','a'],[40000000,4200,1234,'no','b'],
                [50000000,4400,200,'no','c'],[94999999,4500,101,'yes','d'],
                [95000000,4500,2000,'yes','e']]
        self.assertEqual(flow.volumes(trades,100000,4200,4500),[12.34,1.01,15.35])

    def test_refuse_late_incomplete_or_uncalibrated_tape(self):
        row=book(100000)
        tape=dict(start=38,end=98,requestMs=97700,arrivalMs=98200,trades=[])
        self.assertTrue(flow.available(row,tape))
        for edit in (dict(start=41),dict(end=94),dict(arrivalMs=99901),dict(requestMs=94000),
                     dict(requestMs=99000),dict(requestMs=95010)):
            self.assertFalse(flow.available(row,dict(tape,**edit)))
        self.assertFalse(flow.available(dict(row,gap='delay'),tape))
        self.assertFalse(flow.available({'receivedMs':100000},tape))

    def test_asynchronous_download_is_never_used_for_the_triggering_book(self):
        pending=Future()
        comparison={key:dict(models={'regular':True,'stress':True}) for key in ('quotes','flow')}
        with flow.Observer('ticker',40000,comparison) as observer, \
                patch.object(observer.worker,'submit',return_value=pending) as submit, \
                patch.object(flow.risk,'forecast',side_effect=[forecast(.2),forecast(.6)]) as predict, \
                patch.object(flow,'now',return_value=99902):
            signal=dict(bid=4200,ask=4500,prior=[4300,4400])
            row=book(98000)
            observer.update(row,None)
            self.assertNotIn('flowStudy',row)
            observer.update(book(99000),signal)
            predict.assert_not_called()
            pending.set_result(dict(start=37,end=98,requestMs=97900,arrivalMs=98800,
                                    trades=[[90000000,4200,100,'no','t']]))
            later=book(100000)
            observer.update(later,signal)
            observer.update(book(100010),signal)
            self.assertEqual(later['flowStudy']['flow'],[1,0,1])
            self.assertEqual(later['flowStudy']['decisionMs'],100002)
            self.assertNotIn('flow',signal)
            self.assertEqual(submit.call_count,1)
            self.assertEqual(predict.call_count,2)

    def test_latency_and_late_prints_are_audited_without_rewriting_estimates(self):
        rows=[book(t) for t in range(40000,167000,1000)]
        rows[60]['flowStudy']=dict(start=37,end=98,requestMs=97900,arrivalMs=98800,
                                   decisionMs=100050,flow=[0,0,0],quotes=forecast(.2),augmented=forecast(.6))
        # A fill between the quote and the decision's latency cutoff must be ignored.
        trades=[[90000000,4200,500,'no','prior'],[101020000,4200,15000,'no','bid'],
                [104000000,4500,15000,'yes','ask']]
        m=dict(mode='stream',rows=rows,trades=trades,makerBps=0)
        self.assertEqual(replay.replay(m,60)['status'],'Paired')
        s=replay.review(m)['liveFlow']
        self.assertEqual(s['changed'],1)
        self.assertEqual(s['regular']['n'],1)
        self.assertLess(s['regular']['quotes'],s['regular']['augmented'])
        self.assertEqual(rows[60]['flowStudy']['flow'],[0,0,0])
        m['tapeError']='timeout'
        s=replay.review(m)['liveFlow']
        self.assertIsNone(s['changed'])
        self.assertEqual(s['regular']['unknown'],1)
        self.assertIsNone(s['regular']['quotes'])
        m['tapeError']=None
        rows[60]['flowStudy']['arrivalMs']=100200
        self.assertEqual(replay.review(m)['liveFlow']['regular']['unknown'],1)

    def test_worker_outage_is_distinct_from_an_empty_but_available_tape(self):
        pending=Future()
        pending.set_exception(TimeoutError('feed unavailable'))
        with flow.Observer('ticker',40000,{}) as observer,patch.object(observer.worker,'submit',return_value=pending):
            observer.update(book(98000),None)
            row=book(100000)
            observer.update(row,dict(bid=4200,ask=4500,prior=[4300,4400]))
            self.assertEqual(observer.stats,dict(requests=1,failed=1,forecasts=0))
            self.assertNotIn('flowStudy',row)

    def test_download_detects_clock_jump_and_uses_only_public_data(self):
        with patch.object(flow,'read_tape',return_value=[]) as tape, \
                patch.object(flow,'now',side_effect=[100000,1006000]), \
                patch.object(flow.time,'monotonic',side_effect=[1,1.3]):
            self.assertIsNone(flow.download('ticker',100000))
            tape.assert_called_once_with('ticker',39,100)

    def test_old_book_does_not_acquire_a_retrospective_forecast(self):
        m=dict(mode='stream',rows=[book(100000)],trades=[],makerBps=0)
        self.assertIsNone(replay.review(m)['liveFlow'])
