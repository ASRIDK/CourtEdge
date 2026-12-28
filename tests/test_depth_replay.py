import unittest
import depth_replay as d


def sample(i,bid=4700,opp=5000,qty=10000):
    return dict(receivedMs=i*1000,startMs=i*1000-250,yes=[[bid,qty]],no=[[opp,qty]])


def trade(i,side='no',price=4700,qty=10500):
    return [int(i*1e6),price,qty,side,str(i)]


def capture(trades):
    return dict(mode='rest',rows=[sample(i) for i in range(65)],trades=trades,makerBps=0,tapeError=None)


class DepthReplay(unittest.TestCase):
    def test_legacy_recording_with_an_hour_gap_is_flagged_even_without_metadata(self):
        m=capture([])
        self.assertFalse(d.review(m)['interrupted'])
        m['rows'][-1]=sample(3600)
        self.assertTrue(d.review(m)['interrupted'])

    def test_disconnect_marker_on_local_clock_preserves_gap_without_reordering_quotes(self):
        m=capture([trade(2)])
        m['mode']='stream'
        m['rows'][7].update(seq=12,clockUpperMs=340,localReceivedMs=6660)
        m['rows'].insert(8,dict(receivedMs=6662,gap='ConnectionClosedOK'))
        y=d.review(m)
        self.assertEqual(y['gaps'],1)
        self.assertEqual(y['regular']['unknown'],1)
        self.assertEqual(y['top'][8][0],7000)
        self.assertEqual(m['rows'][8]['receivedMs'],6662)
        m['rows'][8]['receivedMs']=5400
        with self.assertRaises(ValueError):d.review(m)

    def test_delayed_frames_and_skipped_sequence_numbers_are_counted_separately(self):
        m=capture([])
        m['mode']='stream'
        for i,row in enumerate(m['rows']):
            row.update(seq=i+1,sourceMs=row['receivedMs']-150,sid=1,kind='orderbook_delta')
        m['rows'][0]['kind']='orderbook_snapshot'
        m['rows'][3]['gap']='Uncertain source time'
        summary=d.review(m)
        self.assertEqual(summary['continuity']['sequenceBreaks'],0)
        self.assertEqual(summary['continuity']['timingFlags'],1)
        self.assertEqual(summary['continuity']['medianUpperAgeMs'],150)
        m['rows'][-1]['seq']+=1
        self.assertEqual(d.review(m)['continuity']['sequenceBreaks'],1)

    def test_one_cent_quotes_cannot_enter_the_research_rule(self):
        m=capture([trade(2)])
        m['rows']=[sample(i,opp=5200) for i in range(65)]
        s=d.review(m)
        self.assertEqual(s['eligible'],0)
        self.assertEqual(s['narrow']['regular']['comparable'],1)
        self.assertEqual(s['narrow']['probes'][0]['regular'][0]['status'],'Exposed')
        self.assertEqual(s['regular']['comparable'],0)

    def test_label_fees_match_original_paper_engine_and_raw_tape_must_be_sorted(self):
        self.assertEqual(d.fee(5000,500,700),87500)
        self.assertEqual(d.fee(5000,500,175,[0]),21900)
        m=capture([trade(3),trade(2)])
        with self.assertRaises(ValueError):d.review(m)

    def test_queue_consumes_volume_before_we_fill_and_cross_before_delay_aborts(self):
        x=d.replay(capture([trade(2,qty=9000),trade(3,qty=1150)]),0)
        self.assertEqual(x['left'],1.5)
        self.assertEqual(x['side'],'yes')
        self.assertLess(x['net'],0)
        x=d.replay(capture([trade(.5,price=4500),trade(3)]),0)
        self.assertEqual(x['status'],'Stale entry')
        self.assertEqual(x['net'],0)

    def test_opposite_fill_during_cancellation_counts(self):
        m=capture([trade(2),trade(4.5,'yes',5000)])
        m['rows'][4]=sample(4,4400)
        x=d.replay(m,0,stop=True)
        self.assertEqual(x['triggerMs'],4000)
        self.assertEqual(x['status'],'Paired')
        self.assertAlmostEqual(x['net'],.15)

    def test_exit_uses_available_depth_after_cancel_and_accounts_for_slippage_and_fee(self):
        m=capture([trade(2),trade(5.1,'yes',5000)])
        m['rows'][4]=sample(4,4400)
        m['rows'][5]=sample(5,4100)
        m['rows'][6]['yes']=[[4300,200],[4000,300]]
        x=d.replay(m,0,stop=True)
        self.assertEqual(x['exitMs'],6000)
        self.assertAlmostEqual(x['exitGross'],-.34)
        self.assertGreater(x['fees'],0)
        self.assertAlmostEqual(x['net'],x['exitGross']-x['fees'])
        self.assertEqual(d.replay(m,0)['status'],'Paired')
        m['rows'][6]['yes'].pop()
        self.assertIsNone(d.replay(m,0,stop=True)['net'])

    def test_skipped_market_data_and_trade_outage_are_never_counted_as_zero(self):
        m=capture([trade(2)])
        m['rows'][7]['gap']='request'
        self.assertIsNone(d.replay(m,0,stop=True)['net'])
        m=capture([])
        m['tapeError']='timeout'
        self.assertIsNone(d.replay(m,0)['net'])
        self.assertIsNone(d.replay(capture([trade(2)]),20)['net'])

    def test_inverse_leg_uses_no_bid_and_separate_stress_execution(self):
        m=capture([trade(3,'yes',5000)])
        m['rows'][61]=sample(61,4300,4400)
        x=d.replay(m,0)
        self.assertEqual(x['side'],'no')
        self.assertAlmostEqual(x['exitGross'],-.35)
        self.assertLess(d.replay(m,0,stress=True)['net'],x['net'])

    def test_overlap_is_reported_per_opportunity_never_as_a_portfolio(self):
        m=capture([trade(2)])
        m['rows'].extend(sample(i) for i in range(65,118))
        y=d.review(m)
        self.assertEqual(y['samples'],118)
        self.assertEqual(y['eligible'],6)
        self.assertEqual(y['regular']['comparable'],6)
        self.assertNotIn('profit',y)

