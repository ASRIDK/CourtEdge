import json
import gzip
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import depth_feed as f


T='KXATPCHALLENGERMATCH-26DEC17TEST-ABC'

def book():
    return {'orderbook_fp':{'yes_dollars':[['0.4600','2'],['0.4700','6.34']],
                            'no_dollars':[['0.4900','5.00']]}}


class DepthFeed(unittest.TestCase):
    def test_sleep_cuts_off_the_capture_before_an_hours_long_tape_request(self):
        import fill_risk
        import depth_replay
        for mode, source in [('stream','connected'),('rest','snapshots')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td, \
                    patch.object(fill_risk,'OUT',Path(td)), patch.object(f,'now',return_value=100000), \
                    patch.object(f,'get',return_value={'series':{'fee_type':'quadratic','fee_multiplier':1}}), \
                    patch.object(f,'read_tape',return_value=[]) as tape,patch('time.sleep'):
                book=dict(receivedMs=100500,yes=[[4500,10]],no=[[5000,10]])
                late=dict(book,receivedMs=7200000)
                with patch.object(f,source,return_value=iter([book,late])):
                    path=f.record(dict(ticker=T,title='Tennis'),180,mode,Path(td))
                tape.assert_called_once_with(T,100,101)
                data=json.loads(gzip.decompress(path.read_bytes()))
                self.assertEqual(len(data['rows']),1)
                self.assertEqual(data['durationMs'],180000)
                self.assertTrue(depth_replay.review(data)['interrupted'])

    def test_deadline_uses_local_receipt_before_exchange_alignment(self):
        book=dict(receivedMs=106000,localReceivedMs=104990)
        self.assertTrue(f.in_window(book,100000,5000))
        for stamp in (99999,105000,106000):
            self.assertFalse(f.in_window(dict(book,localReceivedMs=stamp),100000,5000))

    def test_no_late_first_sample_or_orphaned_partial_file(self):
        with tempfile.TemporaryDirectory() as td,patch.object(f,'now',return_value=100000), \
                patch.object(f,'get',return_value={'series':{'fee_type':'quadratic','fee_multiplier':1}}), \
                patch.object(f,'snapshots',return_value=iter([dict(receivedMs=3600000)])), \
                patch.object(f,'read_tape',return_value=[]) as tape,patch('time.sleep'):
            with self.assertRaises(InterruptedError):
                f.record(dict(ticker=T,title='Tennis'),180,'rest',Path(td))
            self.assertEqual(list(Path(td).iterdir()),[])
            tape.assert_not_called()

    def test_discovery_allows_time_for_dns_after_wake(self):
        import subprocess
        err=subprocess.CalledProcessError(6,['curl'])
        with patch.object(f,'select',side_effect=[err,err,{'ticker':T}]),patch('time.sleep') as wait:
            self.assertEqual(f.discover_active()['ticker'],T)
            self.assertEqual([x.args[0] for x in wait.call_args_list],[1,15])

    def test_request_that_began_before_a_clock_jump_cannot_enter_training(self):
        with patch.object(f,'get',return_value=book()),patch.object(f,'now',side_effect=[1000,1300]):
            self.assertIn('gap',f.sample(T))

    def test_stream_gap_reconnects_without_stale_depth_or_credentials_in_logs(self):
        stream=f.Stream(T)
        event=dict(type='orderbook_snapshot',sid=5,seq=1,sending_ts_ms=1200,
            msg=dict(market_ticker=T,yes_dollars_fp=[['0.50','50']],no_dollars_fp=[['0.49','10']]))
        stream.consume(event,1201)
        second=dict(event,seq=5,msg=dict(event['msg'],yes_dollars_fp=[]))
        self.assertEqual(stream.consume(second,1202)['yes'],[])

    def test_signed_stream_replaces_snapshot_and_detects_a_missing_delta(self):
        state=f.Stream(T)
        snap=dict(type='orderbook_snapshot',sid=4,seq=1,sending_ts_ms=1000,
                  msg=dict(market_ticker=T,yes_dollars_fp=[['0.4500','2']],no_dollars_fp=[['0.51','5']]))
        delta=dict(type='orderbook_delta',sid=4,seq=2,sending_ts_ms=1200,
                   msg=dict(market_ticker=T,ts_ms=1150,price_dollars='0.51',side='no',delta_fp='-1.25'))
        with self.assertRaises(ValueError):state.consume(delta,1200)
        self.assertEqual(state.consume(snap,1050)['no'],[[5100,500]])
        row=state.consume(delta,1210)
        self.assertEqual((row['no'],row['sourceMs'],row['receivedMs']),([[5100,375]],1150,1210))
        with self.assertRaises(ValueError):state.consume(dict(delta,seq=4),1300)
        with self.assertRaises(ValueError):state.consume(dict(delta,seq=3),1310)
        self.assertEqual(state.consume(dict(snap,seq=5),1450)['no'],[[5100,500]])
        with self.assertRaises(ValueError):state.consume(dict(delta,seq=6,msg=dict(delta['msg'],market_ticker='bad')),1500)

    def test_read_only_ws_handshake_signature(self):
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key=Ed25519PrivateKey.generate()
        headers=f.auth('sample',key,1200)
        key.public_key().verify(base64.b64decode(headers['KALSHI-ACCESS-SIGNATURE']),b'1200GET/trade-api/ws/v2')
        self.assertEqual(headers['KALSHI-ACCESS-TIMESTAMP'],'1200')
        self.assertEqual(headers['KALSHI-ACCESS-KEY'],'sample')

    def test_online_decision_retains_a_forecast_before_next_observation(self):
        a=dict(receivedMs=1000,yes=[[4300,1000]],no=[[5300,700]])
        b=dict(a,receivedMs=61000)
        with patch('fill_risk.forecast',return_value={'eligible':False}) as fn,patch.object(f,'now',return_value=61001):
            f.annotate([a,b],dict(models={},timestamp='test'))
        fn.assert_called_once()
        self.assertEqual(b['forecastMs'],61001)
        self.assertFalse(b['forecast']['eligible'])
        self.assertNotIn('forecast',a)

    def test_depth_keeps_levels_and_exact_contract_precision(self):
        self.assertEqual(f.decode(book()),([[4700,634],[4600,200]],[[4900,500]]))
        for price,size in (('.56','1'),('.40002','1'),('.22','2.001'),('.22','-1'),('.47','2')):
            ob=book()
            ob['orderbook_fp']['yes_dollars'].append([price,size])
            with self.assertRaises(ValueError):f.decode(ob)

    def test_gap_is_preserved_and_clock_steps_block_use(self):
        with patch.object(f,'get',side_effect=ValueError('bad')):
            self.assertIn('gap',f.sample(T))
        with patch.object(f,'get',return_value=book()),patch.object(f,'now',side_effect=[1000,900]):
            self.assertIn('gap',f.sample(T))
        with patch.object(f,'get',return_value=book()):
            row=f.sample(T)
            self.assertEqual(row['yes'][0],[4700,634])
            self.assertGreaterEqual(row['receivedMs'],row['startMs'])
            self.assertIsNone(row['sourceMs'])

    def test_reject_other_domains_and_registered_events(self):
        f.validate(T,set())
        for ticker in ('THING-ABC',T+'/orders',T+'?key=x'):
            with self.assertRaises(ValueError):f.validate(ticker,set())
        with self.assertRaises(ValueError):f.validate(T,{T.rsplit('-',1)[0]})

    def test_sealed_capture_preserves_tape_boundary_and_explicit_gaps(self):
        with tempfile.TemporaryDirectory() as td,patch.object(f,'read_tape',return_value=[[100500000,4600,500,'no','one']]) as tape:
            path=Path(td)/'sample'
            meta={'ticker':T,'mode':'rest','startMs':100100}
            f.seal(path,meta,[{'receivedMs':100110,'gap':'bad'},{'receivedMs':103002,'yes':[[4700,2]],'no':[[4900,2]]}])
            tape.assert_called_once_with(T,100,104)
            s=json.loads(gzip.decompress(path.read_bytes()))
            self.assertTrue(s['rows'][0]['gap'])
            self.assertEqual(s['trades'][0][-1],'one')
            self.assertGreater(s['tapeReceivedMs'],s['rows'][-1]['receivedMs'])
            with self.assertRaises(FileExistsError):f.seal(path,meta,s['rows'])
