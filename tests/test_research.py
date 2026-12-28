"""Offline regression tests for the research library, segmentation and public books."""
from decimal import Decimal as D
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from database import session,put
from ingest import windows,replay,scan
from library import identify
from markets import availability,capture,cost,evaluate,flag_unverified,levels,match_contracts,scenario
from research import history_stats,size_stats


class BookTests(unittest.TestCase):
    def test_kalshi_direct_member_rounding_rebates_accumulate_across_depth(self):
        steps=[(D(p),D('.01')) for p in ('.50','.51','.52','.53')]
        k=([(D('.49'),1)],steps)
        p=([(D('.36'),5)],[(D('.4'),5)])
        route=scenario([k,p,p],D('.04'),D('.07'),D(0))[0]
        self.assertEqual(route['fee'],1.75)
        self.assertEqual(route['blocked'],'Below $1 floor')

    def test_settlement_checks_are_clause_specific_and_never_assume_equal_payouts(self):
        import research
        k='If either player withdraws prior to the first point, both markets resolve to $0.50 per contract.'
        p='If the match does not begin due to a walkover, withdrawal, or cancellation, this market will resolve to the last fair market price.'
        self.assertEqual(research.settlement(k,p),'Different walkover payouts')
        self.assertEqual(research.settlement(k.replace('$0.50 per contract','a fair price'),p),
                         'Unverified settlement')
        self.assertEqual(research.settlement(k,'The last fair market price is displayed.'),'Unverified settlement')
        self.assertEqual(research.settlement(None,None),'Unverified settlement')
        self.assertEqual(research.settlement(k.replace('$0.50 per contract','a fair price'),
            'If the match is canceled (not played at all), this market will resolve to 50-50.'),
            'Different cancellation payouts')

    def test_orders_are_sorted_and_kalshi_asks_come_from_no_bids(self):
        bids,asks=levels(dict(orderbook_fp=dict(
            yes_dollars=[['0.10','2'],['0.35','4']],no_dollars=[['0.57','5'],['0.33','2']])),True)
        self.assertEqual(bids[0],(D('.35'),4))
        self.assertEqual(asks[0],(D('.43'),5))
        with self.assertRaises(ValueError):
            levels(dict(bids=[dict(price='.4',size='1')],asks=[dict(price='.39',size='2')]),False)

    def test_thin_top_price_is_not_the_ten_contract_cost(self):
        depth=[(D('.4'),D('1')),(D('.6'),D('9'))]
        self.assertEqual(cost(depth,10,D(0),D('.0001'))[0],D('5.8'))
        self.assertIsNone(cost(depth,11,D('.05'),D('.0001')))
        k=([(D('.30'),10)],depth)
        p0=([(D('.50'),10)],[(D('.55'),10)])
        p1=([(D('.45'),10)],[(D('.50'),10)])
        paths=scenario([k,p0,p1],10,D('.07'),D('.05'))
        self.assertEqual(paths[0]['raw'],10)
        self.assertAlmostEqual(paths[0]['net'],-10.93)
        self.assertEqual(paths[1]['raw'],-25)

    def test_missing_venue_state_is_not_open(self):
        self.assertEqual(availability({},3),'Status unknown')
        state=dict(exchange_active=True,trading_active=True,exchange_index_statuses=[
            dict(exchange_index=3,exchange_active=True,trading_active=False)])
        self.assertEqual(availability(state,3),'Trading paused')
        self.assertEqual(availability(state,0),'Status unknown')
        state['exchange_index_statuses'][0]['trading_active']=True
        self.assertEqual(availability(state,3),'Open')

    def test_notional_and_minimum_share_filters_apply_to_each_route(self):
        books=[([(D('.02'),628)],[(D('.04'),223)]),
               ([(D('.014'),349)],[(D('.015'),D('12.33')),(D('.03'),440)]),
               ([(D('.985'),12)],[(D('.986'),349)])]
        payload=dict(qty=10,venueStatus='Open',flag='Comparable',kRate='.07',pRate='.05')
        raw,net=evaluate(payload,books)
        self.assertEqual((raw,net,payload['netRoute']),(.5,-2.9381,0))
        self.assertEqual(payload['paths'][1]['blocked'],'Below $1 floor')
        self.assertIsNone(payload['paths'][1]['net'])
        self.assertAlmostEqual(payload['sizes'][50][1]['net'],-.89514)
        payload.update(minimums=[5,20])
        self.assertEqual(evaluate(payload,books),(.5,None))
        self.assertEqual(payload['paths'][0]['blocked'],'Below share minimum')
        self.assertEqual(payload['flag'],'Below minimum')
        payload.update(venueStatus='Trading paused')
        self.assertEqual(evaluate(payload,books),(.5,None))
        self.assertEqual(payload['sizes'],{})
        self.assertTrue(all(path['net'] is None for path in payload['paths']))

    def test_paused_or_stale_book_cannot_yield_modeled_gap(self):
        pair=dict(ticker='T',event='E',exchange=3,tokens=['A','B'],condition='cond',fees=dict(rate=.05,exponent=1),
                  enabled=True,names=['A','B'])
        def book(task):
            outcome,key,_=task
            return dict(start=99800,received=100000,source=None if key=='T' else stamp,
                        venue=outcome,key=key,levels=([(D('.3'),50)],[(D('.4'),50)]))
        for active,stamp,expected in [(False,99999,'Trading paused'),(True,20000,'Check timestamp'),
                                      (True,None,'Check timestamp'),(True,99999,'Comparable')]:
            status=dict(exchange_active=True,trading_active=active,
                        exchange_index_statuses=[dict(exchange_index=3,exchange_active=True,trading_active=active)])
            with patch('markets.fetch_book',side_effect=book),patch('markets.get',return_value=status):
                books,row=capture(pair,'capture',10,D('.07'))
            self.assertEqual(len(books),3)
            self.assertEqual(json.loads(row[-1])['flag'],expected)
            self.assertEqual(json.loads(row[-1])['settlement'],'Unverified settlement')
            self.assertEqual(row[-3],20.)
            self.assertEqual(row[-2] is not None,expected=='Comparable')

    def test_player_order_can_reverse_and_double_matches_are_excluded(self):
        kalshi=[dict(status='active',market_type='binary',ticker=n,event_ticker='S-1',yes_sub_title=n,
                     expected_expiration_time='2026-12-17T13:00:00Z') for n in ('Bob','Anna')]
        p=dict(sportsMarketType='moneyline',acceptingOrders=True,outcomes='["Anna","Bob"]',
               clobTokenIds='["X","Y"]',gameStartTime='2026-12-17T11:00:00Z',question='A vs B',
               conditionId='C',id='1')
        events=[dict(slug='demo',markets=[p])]
        self.assertEqual(match_contracts(kalshi,events)[0]['ticker'],'Anna')
        events[0]['markets'].append(dict(p,id='2'))
        self.assertEqual(match_contracts(kalshi,events),[])
        events[0]['markets']=[dict(p,gameStartTime='2026-12-18T12:00:00Z')]
        self.assertEqual(match_contracts(kalshi,events),[])

    def test_skip_missing_minutes(self):
        h=history_stats({'a':dict(data=[[0,.4,.42,0],[120,.4,.41,1],[180,.4,.42,2],[240,.4,.41,3]])})
        self.assertEqual((h['observed'],h['followed'],h['returns']),(4,1,1))

    def test_size_stats_count_an_observation_once_and_show_floor_effect(self):
        sizes={'10':[dict(net=-3),dict(net=None,blocked='Below $1 floor',avgCost=99.5,fee=.2)],
               '50':[dict(net=2),dict(net=1)]}
        stats=size_stats({'a':[dict(status='Open',sizes=sizes),dict(status='Trading paused',sizes=sizes)]})
        self.assertEqual((stats[0]['best'],stats[0]['excludedByFloor']),(-3,1))
        self.assertEqual((stats[1]['aboveZero'],stats[1]['observations'],stats[1]['best']),(1,1,2))
        self.assertIsNone(stats[2]['median'])


class LibraryTests(unittest.TestCase):
    def test_reel_boundaries_if_cached(self):
        path=Path(__file__).resolve().parents[1]/'data/recordings/test-reel.mp4'
        if not path.exists():self.skipTest('Run python3 tests/make_reel.py with the validation clips')
        fps,intervals=scan(path)
        self.assertEqual(fps,30)
        self.assertEqual(intervals,[(45,252),(297,474),(519,721),(766,973)])

    def test_repeat_and_cut_boundaries(self):
        samples=[(i,i<40 or i>=60,False,1.) for i in range(0,100,10)]
        self.assertEqual(windows(samples,10,100),[(0,40),(60,100)])
        a=np.zeros((5,20,20))
        self.assertTrue(replay(a,60,[(60,a)]))
        self.assertFalse(replay(a+10,60,[(60,a)]))

    def test_ambiguous_names_rejected(self):
        left=dict(player1='Alice Ben',player2='Eve Davis')
        with self.assertRaises(ValueError):
            identify('usopen_2021_ben_davis',[left,left])

    def test_snapshot_upsert_and_status_migration(self):
        with tempfile.TemporaryDirectory() as td,session(Path(td)/'test.sqlite3') as db:
            row=('id','batch','event',1,'[]',.1,.08,'{"flag":"Comparable"}')
            put(db,'comparisons',[row,row])
            flag_unverified(db)
            result=db.execute('SELECT * FROM comparisons').fetchall()
            self.assertEqual(len(result),1)
            self.assertIsNone(result[0]['modeled_gap'])
            self.assertEqual(json.loads(result[0]['payload'])['flag'],'Status unknown')
