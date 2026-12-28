import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal as D

import courtside as cs
from markets import match_contracts


def fixture():
    k=[dict(ticker='KXATPMATCH-M-'+name,event_ticker='KXATPMATCH-M',yes_sub_title=name,
            exchange_index=3,expected_expiration_time='2026-12-17T14:30:00Z',
            market_type='binary',status='active') for name in ('Anna','Bob')]
    m=dict(id='42',sportsMarketType='moneyline',acceptingOrders=True,question='Anna vs Bob',
           outcomes=['Anna','Bob'],clobTokenIds=['1','2'],conditionId='abc',
           gameStartTime='2026-12-17T12:05:00Z')
    e=dict(slug='anna-bob',gameId=123,live=True,ended=False,score='6-2, 1-0',period='S2',markets=[m])
    return k,e


def order(task):
    venue,key,_=task
    return dict(venue=venue,key=key,source=1000 if venue=='Polymarket' else None,
                start=1000,received=1100,levels=([(D('.42'),D(4))],[(D('.46'),D(5))]))


class PublicCapture(unittest.TestCase):
    def test_capture_feedback_separates_test_prices_and_flags_missing_alignment(self):
        rows=[dict(status='Ready',laterBid=.42,linked=False),dict(status='Stale',laterBid=None,linked=False)]
        result=cs.feedback(dict(mode='public',rows=rows))
        self.assertEqual((result['ready'],result['followed'],result['linked']),(1,1,0))
        self.assertIn('video',result['next'])
        self.assertIn('synthetic',cs.feedback(dict(mode='demo',rows=rows))['next'])

    def test_auto_refreshes_stale_fixture_list_before_choosing(self):
        pair=match_contracts(fixture()[0],[fixture()[1]])[0]
        second=dict(pair,slug='another')
        with patch.object(cs,'identify',side_effect=[ValueError('ended'),second]):
            self.assertEqual(cs.choose([pair,second]),second)
        with patch.object(cs,'identify',return_value=dict(pair,live=False)):
            self.assertIsNone(cs.choose([pair]))

    def test_sports_feed_requires_an_exact_fixture_and_preserves_service_side(self):
        pair=match_contracts(fixture()[0],[fixture()[1]])[0]
        message={'slug':'anna-bob','leagueAbbreviation':'tennis-itf','period':'S2',
                 'score':'6-2, 1-0','live':True,'ended':False,'liveState':{'sport':'tennis',
                 'tennis':{'homePoints':'40','awayPoints':'30','serving':'home','tiebreak':False}}}
        score=cs.score_message(pair,message,1200)
        self.assertEqual((score['points'],score['serving'],score['receivedMs']),(['40','30'],'home',1200))
        for change in (dict(slug='anna-bob-other'),dict(gameId=999),dict(slug=None,gameId=123)):
            self.assertIsNone(cs.score_message(pair,dict(message,**change),1200))
        self.assertEqual(cs.score_message(pair,dict(message,ended=True),1200)['state'],'Ended')

    def test_sports_feed_pong_and_never_replay_unrelated_scores(self):
        from threading import Event
        from unittest.mock import MagicMock
        stop=Event()
        k,e=fixture()
        pair=match_contracts(k,[e])[0]
        messages=iter(['ping',json.dumps({'slug':'other'}),json.dumps({'slug':pair['slug'],
                      'live':True,'score':'1-1','liveState':{'sport':'tennis'}})])
        sock=MagicMock()
        def recv(timeout):
            s=next(messages)
            if '1-1' in s:stop.set()
            return s
        sock.recv.side_effect=recv
        with tempfile.TemporaryDirectory() as td:
            with (Path(td)/'scores').open('w+') as out:
                cs.listen(sock,pair,stop,out)
                out.seek(0)
                self.assertEqual(json.loads(out.read())['score'],'1-1')
        sock.send.assert_called_once_with('pong')

    def test_schedule_does_not_confirm_play(self):
        k,e=fixture()
        self.assertEqual(match_contracts(k,[e])[0]['gameId'],123)
        self.assertEqual(cs.phase(e),'Live')
        self.assertEqual(cs.phase(dict(e,live=False)),'Unconfirmed')
        self.assertEqual(cs.phase(dict(e,ended=True)),'Ended')
        self.assertEqual(cs.phase(dict(e,closed=True)),'Ended')

    def sample(self,change=None,failed=False,active=True):
        k,e=fixture()
        pair=match_contracts(k,[e])[0]
        if change:change(e)
        status=dict(exchange_active=True,trading_active=active,exchange_index_statuses=[
            dict(exchange_index=3,exchange_active=True,trading_active=True)])
        def book(task):
            if failed and task[1]=='1':raise ValueError('bad price')
            return order(task)
        def fetch(url):
            if 'exchange/status' in url:return status
            if 'events/slug' in url:return e
            return {'markets':k}
        with patch.object(cs,'get',side_effect=fetch),patch.object(cs,'fetch_book',side_effect=book),patch.object(cs,'now',return_value=1200):
            return cs.poll(pair)

    def test_snapshot_preserves_price_ladder_score_and_receipt(self):
        r=self.sample()
        self.assertEqual(r['state'],'Live')
        self.assertEqual(r['score'],'6-2, 1-0')
        self.assertEqual(r['knownMs'],1200)
        self.assertEqual(r['status'],'Ready')
        self.assertEqual(r['books'][1]['levels'][0][0],['0.42','4'])
        self.assertEqual(r['scoreReceivedMs'],1200)
        self.assertEqual(r['books'][1]['source'],1000)
        self.assertIsNone(r['books'][0]['source'])

    def test_partial_samples_are_retained_without_forward_filling(self):
        r=self.sample(failed=True)
        self.assertEqual(r['status'],'Incomplete')
        self.assertIsNone(r['books'][1])
        self.assertEqual(r['books'][2]['key'],'2')
        self.assertIn('polyA',r['errors'])
        self.assertEqual(self.sample(active=False)['status'],'Trading paused')

    def test_changed_game_or_token_mapping_is_rejected(self):
        for edit in (lambda e:e.update(gameId=124),
                     lambda e:e['markets'][0].update(clobTokenIds=['2','1']),
                     lambda e:e.update(slug='anna-bob-next-week')):
            r=self.sample(edit)
            self.assertEqual(r['status'],'Identity mismatch')
            self.assertIsNone(r['score'])

    def test_no_stale_future_or_out_of_order_book_is_ready(self):
        for field,value in [('source',1201),('source',-30000),('source',None),('received',999)]:
            r=self.sample()
            r['books'][1][field]=value
            self.assertEqual(cs.quality(r),'Check clock')

    def test_capture_is_unique_and_keeps_interrupted_rows_separate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            k,e=fixture()
            pair=match_contracts(k,[e])[0]
            row=self.sample()
            with patch.object(cs,'poll',return_value=row),patch.object(cs,'score_feed'):
                a=cs.record(pair,1,2,root=root)
                b=cs.record(pair,1,2,root=root)
            self.assertNotEqual(a,b)
            self.assertEqual(json.loads((a/'meta.json').read_text())['ticker'],pair['ticker'])
            self.assertEqual(json.loads((a/'books.jsonl').read_text())['score'],e['score'])
            with (a/'books.jsonl').open('a') as f:f.write('{"incomplete"')
            report=cs.summarize(a)
            self.assertEqual(report['linked'],0)
            self.assertEqual(report['rows'][0]['quotes'][0]['bid'],.42)
            self.assertEqual(len(report['rows']),1)

    def test_only_good_public_windows_get_later_bid_observations(self):
        row=self.sample()
        def q(ms,status='Ready'):
            return dict(row,startMs=ms,knownMs=ms+200,status=status)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)
            k,e=fixture()
            meta=dict(match_contracts(k,[e])[0],mode='public',intervalMs=3000,startMs=1000)
            (path/'meta.json').write_text(json.dumps(meta))
            for gap,status,expected in [(7000,'Ready',.42),(8500,'Ready',None),(7000,'Incomplete',None)]:
                with (path/'books.jsonl').open('w') as f:
                    for r in [q(1000),q(4000,status),q(gap)]:cs.write_line(f,r)
                report=cs.summarize(path)
                self.assertEqual(report['rows'][0]['laterBid'],expected)
                self.assertIsNone(report['rows'][-1]['laterBid'])
                self.assertEqual(report['linked'],0)

    def test_a_real_join_needs_a_fresh_score_and_verified_video_clock(self):
        row=self.sample()
        motion={'state':'Active'}
        wire={'state':'Live','score':row['score'],'points':['30','15']}
        self.assertTrue(cs.linked('public',row,wire,motion))
        self.assertFalse(cs.linked('public',row,dict(wire,score='6-2, 2-0'),motion))
        for mode,r,s,m in [('demo',row,wire,motion),('public',row,None,motion),
                           ('public',row,wire,None),('public',dict(row,status='Check clock'),wire,motion),
                           ('public',row,dict(wire,state='Ended'),motion)]:
            self.assertFalse(cs.linked(mode,r,s,m))


class SharedClock(unittest.TestCase):
    def test_public_logic_with_mock_feed_binds_video_score_and_book_in_same_session(self):
        import cv2 as cv
        import session_video
        from threading import Event
        source=cs.ROOT/'data/validation/game1.mp4'
        if not source.exists():self.skipTest('Needs validation MP4')
        anchor=cs.now()
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)
            cap=cv.VideoCapture(str(source))
            with patch.object(cv,'VideoCapture',return_value=cap):
                result=session_video.record_video(path,Event(),(anchor,0),(anchor,0),
                    source='https://example.com/fixture',pace=False)
            self.assertEqual(result['mode'],'public')
            frames=list(cs.lines(path/'frames.jsonl'))
            f=next(row for row in frames if row.get('state'))
            t=f['availableMs']
            k,e=fixture()
            meta=dict(match_contracts(k,[e])[0],mode='public',intervalMs=3000,startMs=anchor)
            (path/'meta.json').write_text(json.dumps(meta))
            with (path/'scores.jsonl').open('w') as stream:
                cs.write_line(stream,dict(slug=meta['slug'],score=e['score'],state='Live',receivedMs=t-20))
            row=PublicCapture().sample()
            with (path/'books.jsonl').open('w') as stream:
                for ms in (t-1,t,t+10000):
                    cs.write_line(stream,dict(row,startMs=ms,knownMs=ms+50))
            review=cs.summarize(path)
            self.assertEqual([r['linked'] for r in review['rows']],[False,True,False])
            self.assertEqual(review['rows'][1]['frame'],f['frame'])
            frame_log=path/'frames.jsonl'
            original=frame_log.read_bytes()
            frame_log.write_bytes(original.replace(b'Active',b'Quiet'))
            self.assertEqual(cs.summarize(path)['linked'],0)
            frame_log.write_bytes(original)
            (path/'court.mp4').write_bytes(b'different video')
            self.assertEqual(cs.summarize(path)['linked'],0)

    def test_feed_identity_and_direct_source_required(self):
        pair=match_contracts(fixture()[0],[fixture()[1]])[0]
        config=dict(ticker=pair['ticker'],slug=pair['slug'],gameId=123,source='https://example.com/court.m3u8')
        self.assertIsNone(cs.feed_clock(pair,config))
        timed=dict(config,verifiedContinuous=True,firstFrameUtcMs=1000,clockErrorMs=50)
        self.assertEqual(cs.feed_clock(pair,timed),(1000,50))
        # Some ITF events expose the condition ID without a numeric game ID.
        fallback=dict(pair,gameId=None)
        with self.assertRaises(ValueError):cs.feed_clock(fallback,dict(timed,gameId=None))
        self.assertEqual(cs.feed_clock(fallback,dict(timed,gameId=None,condition='abc')),(1000,50))
        for change in (dict(ticker='other'),dict(slug='other'),dict(gameId=321),dict(source='file:///video'),
                       dict(clockErrorMs=-1),dict(firstFrameUtcMs=None)):
            with self.assertRaises(ValueError):cs.feed_clock(pair,dict(timed,**change))

    def test_motion_uses_only_frames_processed_before_request_and_never_uses_stale_data(self):
        f=dict(frame=72,ptsMs=2400,frameMs=1000,receivedMs=1050,availableMs=1260,
               far=7,near=18,state='Active',clockErrorMs=30)
        self.assertIsNone(cs.motion_at(f,1259))
        self.assertEqual(cs.motion_at(f,1260)['state'],'Active')
        self.assertIsNone(cs.motion_at(f,2971))
        for change in (dict(frameMs=None),dict(receivedMs=1400),dict(state=None),dict(frameMs=1100)):
            self.assertIsNone(cs.motion_at(dict(f,**change),1500))

    def test_one_video_feature_path_for_both_live_and_offline(self):
        import cv2 as cv
        import vision_guard as vg
        clip=vg.ROOT/'data/validation/game1.mp4'
        if not clip.exists():self.skipTest('Needs validation MP4')
        expected,_=vg.measure(clip,verify_clock=True)
        cap=cv.VideoCapture(str(clip))
        detector=vg.MotionTracker(30)
        rows=[]
        try:
            i=0
            while cap.grab():
                if i%6==0:
                    value=detector.push(i,cap.retrieve()[1])
                    if value is not None:rows.append((round(i*1000/30),*value))
                i+=1
        finally:
            cap.release()
        self.assertEqual(rows,expected)
        self.assertTrue(any(far is not None for _,far,_ in rows))

    def test_demo_can_never_be_a_market_observation(self):
        from session_video import RECORDINGS, OUT
        if not (RECORDINGS/'test-reel.mp4').is_file() or not OUT.is_file():
            self.skipTest('Requires a local test reel and motion threshold')
        with tempfile.TemporaryDirectory() as td:
            folder=cs.demo(root=Path(td),pace=False)
            session=cs.summarize(folder)
            self.assertEqual(session['mode'],'demo')
            self.assertEqual(session['frames'],973)
            self.assertGreater(session['withMotion'],0)
            self.assertEqual(session['linked'],0)
            self.assertTrue(all(r['status']=='Test only' for r in session['rows']))
            self.assertTrue(all(r['motion'] is None or r['motion']['availableMs']<=r['startMs']
                                for r in session['rows']))
            self.assertTrue((folder/'court.mp4').is_file())

    def test_stream_messages_do_not_leak_back_in_time_or_survive_a_gap(self):
        scores=[{'receivedMs':1000,'state':'Live','score':'2-1'},
                {'receivedMs':1002,'state':'Live','score':'2-2'},
                {'receivedMs':1004,'error':'Disconnected'}]
        self.assertEqual(cs.latest(scores,1001,'receivedMs',10000)['score'],'2-1')
        self.assertIsNone(cs.latest(scores,999,'receivedMs',10000))
        self.assertIsNone(cs.latest(scores,1005,'receivedMs',10000))
        self.assertIsNone(cs.latest(scores[:2],11003,'receivedMs',10000))
