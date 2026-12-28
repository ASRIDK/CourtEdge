import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import depth_feed as f
import execution as e

T='KXATPCHALLENGERMATCH-26DEC17TEST-ABC'
KEY_ID='01234567-1234-1234-1234-0123456789ab'


class Link(unittest.TestCase):
    def test_clock_jump_keeps_gap_and_recalibrates_with_new_subscription(self):
        sessions=[MagicMock(),MagicMock()]
        for socket in sessions:
            socket.__enter__.return_value=socket
        sessions[0].recv.side_effect=['snapshot','jump',TimeoutError()]
        sessions[1].recv.side_effect=['new snapshot',TimeoutError()]
        frames=[dict(kind='orderbook_snapshot',clockLowerMs=10,clockUpperMs=20),
                dict(kind='orderbook_delta',gap='Clock discontinuity'),
                dict(kind='orderbook_snapshot',clockLowerMs=-10,clockUpperMs=5)]
        with patch('websockets.sync.client.connect',side_effect=sessions) as connect, \
                patch.object(f,'receive_frame',side_effect=frames) as parse, patch('time.sleep'):
            rows=list(f.streaming(T,20))
            self.assertEqual(connect.call_count,2)
            self.assertEqual(rows,frames)
            self.assertEqual(parse.call_args_list[1].args[-1],(10,20))
            self.assertIsNone(parse.call_args_list[2].args[-1])

    def test_temporary_discovery_trouble_retries_without_access_to_trading(self):
        import subprocess
        err=subprocess.CalledProcessError(28,['curl'])
        with patch.object(f,'select',side_effect=[err,{'ticker':T}]),patch.object(f,'stream_ready',return_value=True), \
                patch.object(f,'record',return_value=Path('data.gz')) as record,patch('time.sleep'):
            self.assertIn('Stream',e.capture(120))
            record.assert_called_once_with({'ticker':T},120,mode='stream')

    def test_no_retry_after_rejected_signature(self):
        with patch.object(f,'streaming',return_value=iter([{'gap':'Handshake HTTP 401'}])) as streaming,patch('time.sleep'):
            with self.assertRaises(ValueError):f.check_link(T)
            self.assertEqual(streaming.call_count,1)

    def test_recover_before_first_snapshot(self):
        book={'kind':'orderbook_snapshot','seq':1}
        with patch.object(f,'streaming',side_effect=[iter([{'gap':'TimeoutError'}]),iter([book])]),patch('time.sleep'):
            self.assertEqual(f.check_link(T),book)

    def test_local_disable_only_drops_verification(self):
        with patch.object(f,'streaming',return_value=iter([dict(kind='orderbook_snapshot',seq=1)])):
            f.check_link(T,enable=True)
        f.disable_stream()
        self.assertFalse(f.stream_ready())
        self.assertTrue(self.key.exists() and self.id.exists())

    def test_slow_parsing_does_not_inflate_socket_transit_time(self):
        state=f.Stream(T)
        snapshot=dict(type='orderbook_snapshot',sid=5,seq=1,sending_ts_ms=1200,
            msg=dict(market_ticker=T,yes_dollars_fp=[['0.50','50']],no_dollars_fp=[['0.49','10']]))
        wall_and_mono=(1150,5.15)
        row=f.receive_frame(state,json.dumps(snapshot),wall_and_mono,(1000,5.0),None)
        self.assertNotIn('gap',row)
        jumped=f.receive_frame(state,json.dumps(snapshot),(1300,5.15),(1000,5.0),None)
        self.assertEqual(jumped['gap'],'Clock discontinuity')

    def test_failed_connection_before_a_book_does_not_leave_private_journals(self):
        market={'ticker':T,'title':'Tennis'}
        with patch.object(f,'get',return_value={'series':{'fee_type':'quadratic','fee_multiplier':1}}), \
                patch.object(f,'streaming',return_value=iter([{'gap':'HTTP 401'}])):
            with self.assertRaises(ValueError):f.record(market,15,'stream',root=self.home)
            self.assertEqual(list(self.home.glob('*.partial')),[])

    def test_server_ahead_is_bounded_by_subscription_round_trip(self):
        bounds=f.clock_bounds(1000,1200,1260)
        row=dict(receivedMs=1400,sourceMs=1460,sendingMs=1470)
        f.align(row,bounds)
        self.assertNotIn('gap',row)
        self.assertEqual(row['localReceivedMs'],1400)
        self.assertGreaterEqual(row['receivedMs'],1660)
        for ts in (2000,-500):
            bad=dict(receivedMs=1400,sourceMs=ts,sendingMs=ts)
            f.align(bad,bounds)
            self.assertIn('gap',bad)
        for args in ((1000,3000,3500),(1000,1200,None),(1000,1200,9800),(1200,1100,1150)):
            self.assertIsNone(f.clock_bounds(*args))

    def test_forecast_decision_time_uses_same_conservative_bound(self):
        rows=[dict(receivedMs=t,yes=[[4600,50]],no=[[5000,50]],clockUpperMs=210) for t in (1000,61000)]
        with patch.object(f,'now',return_value=60796),patch('fill_risk.forecast',return_value={}):
            f.annotate(rows,dict(models={}))
        self.assertEqual(rows[-1]['forecastMs'],61006)

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        self.downloads=self.home/'Downloads'
        self.downloads.mkdir(mode=0o700)
        self.key=self.downloads/'EdgeCourt.txt'
        self.key.write_bytes(Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        self.id=self.downloads/'EdgeCourt.id'
        self.id.write_text(KEY_ID+'\n')
        for ctx in (patch.object(Path,'home',return_value=self.home),patch.dict(os.environ,{},clear=True)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_explicit_download_pair_and_no_silent_fallback_for_partial_env(self):
        self.assertEqual(f.credentials()[0],KEY_ID)
        os.environ['KALSHI_API_KEY_ID']=KEY_ID
        with self.assertRaises(ValueError):f.credentials()
        os.environ['KALSHI_PRIVATE_KEY_PATH']=str(self.key)
        self.assertEqual(f.credentials()[0],KEY_ID)

    def test_never_treat_pem_or_arbitrary_input_as_id(self):
        for wrong in ('EdgeCourt',self.key.read_text(),KEY_ID+'\nheader: bad',''):
            self.id.write_text(wrong)
            with self.assertRaisesRegex(ValueError,'Key ID'):f.credentials()
        self.id.unlink()
        with self.assertRaisesRegex(ValueError,'Key ID'):f.credentials()

    def test_proof_of_live_snapshot_required_before_scheduling(self):
        self.assertFalse(f.stream_ready())
        with patch.object(f,'streaming',return_value=iter([dict(gap='Unavailable')])):
            with self.assertRaises(ValueError):f.check_link(T,enable=True)
        self.assertFalse(f.stream_ready())
        with patch.object(f,'streaming',return_value=iter([dict(kind='orderbook_snapshot',seq=1)])):
            f.check_link(T,enable=True)
        self.assertTrue(f.stream_ready())
        self.assertNotIn(KEY_ID,f.marker().read_text())
        self.assertNotIn('PRIVATE KEY',f.marker().read_text())
        self.id.write_text('11234567-1234-1234-1234-0123456789ab')
        self.assertFalse(f.stream_ready())

    def test_handshake_has_one_fixed_channel_and_never_logs_headers(self):
        socket=MagicMock()
        socket.__enter__.return_value=socket
        socket.recv.side_effect=[json.dumps(dict(type='subscribed')),
            json.dumps(dict(type='orderbook_snapshot',sid=7,seq=1,sending_ts_ms=1200,
                 msg=dict(market_ticker=T,yes_dollars_fp=[['0.50','50']],no_dollars_fp=[['0.49','10']]))),
            TimeoutError()]
        with patch('websockets.sync.client.connect',return_value=socket) as connect,patch.object(f,'now',return_value=1220):
            output=list(f.streaming(T,10))
        self.assertEqual(connect.call_args.args[0],'wss://external-api-ws.kalshi.com/trade-api/ws/v2')
        self.assertEqual(json.loads(socket.send.call_args.args[0]),
            {'id':1,'cmd':'subscribe','params':{'channels':['orderbook_delta'],'market_tickers':[T]}})
        socket.send.assert_called_once()
        self.assertEqual(output[0]['seq'],1)
        self.assertNotIn(KEY_ID,json.dumps(output))

    def test_rest_continues_if_stream_ever_becomes_unavailable(self):
        with patch.object(f,'stream_ready',return_value=True),patch.object(f,'select',return_value={'ticker':T}), \
                patch.object(f,'record',side_effect=[ValueError('bad'),Path('safe.gz')]) as record:
            status=e.capture(120)
        self.assertIn('safe.gz',status)
        self.assertEqual([x.kwargs['mode'] for x in record.call_args_list],['stream','rest'])
        self.assertNotIn('bad',status)

