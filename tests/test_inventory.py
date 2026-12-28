import unittest
import inventory as study


def window(t,*prints,bid=4700,ask=5000,exit_bid=4400,exit_ask=5300):
    return dict(time=t,bid=bid,ask=ask,closeBid=exit_bid,closeAsk=exit_ask,trades=list(prints),ticker='X')


def hit(p=4700,q=5500,side='no',ms=3000):
    return [ms*1000,p,q,side,'trade']


class Inventory(unittest.TestCase):
    def test_comparisons_keep_unknowns_and_do_not_mix_events_between_partitions(self):
        with self.assertRaises(ValueError):study.compare(dict(train=['match'],check=['match']))
        rows=[
            dict(event='a',rules={'minute':{'regular':dict(net=-.20)},'resting':{'regular':dict(net=.05)}}),
            dict(event='b',rules={'minute':{'regular':dict(net=.15)},'resting':{'regular':dict(net=None)}}),
            dict(event='c',rules={'minute':{'regular':dict(net=None)},'resting':{'regular':dict(net=.9)}})]
        result=study.paired(rows,'regular')
        self.assertEqual(result['improvement'],.25)
        self.assertEqual(result['complete'],1)
        self.assertEqual(result['unknown'],2)

    def test_existing_queue_credit_carries_to_next_minute_without_new_risk(self):
        x=window(60,hit(),hit(5000,4900,'yes'))
        y=window(120,hit(5000,600,'yes',50))
        a=study.trade(x,y,0,False,False)
        b=study.trade(x,y,0,False,True)
        self.assertLess(a['net'],0)
        self.assertEqual(b['net'],.15)
        self.assertEqual(b['extended'],True)
        self.assertEqual(b['left'],0)

    def test_continuation_does_not_increase_a_partial_leading_leg_or_add_contracts(self):
        x=window(60,hit(q=5100))
        y=window(120,hit(),hit(5000,5500,'yes'))
        a=study.trade(x,None,0,False,False)
        b=study.trade(x,y,0,False,True)
        self.assertEqual(a,b)
        self.assertEqual(b['left'],1)
        self.assertFalse(b['extended'])

    def test_missing_followup_fails_closed_only_for_requested_extension(self):
        x=window(60,hit())
        self.assertIsNone(study.trade(x,None,0,False,True)['net'])
        self.assertIsNone(study.trade(x,window(180),0,False,True)['net'])
        self.assertIsNotNone(study.trade(x,None,0,False,False)['net'])
        y=window(60,hit(),hit(5000,5500,'yes'))
        self.assertEqual(study.trade(y,None,0,False,True)['net'],.15)

    def test_one_extra_minute_can_cost_more_and_it_replaces_the_original_exit(self):
        x=window(60,hit())
        y=window(120,exit_bid=2000)
        b=study.trade(x,y,0,False,True)
        self.assertLess(b['net'],study.trade(x,None,0,False,False)['net'])
        self.assertEqual(b['net'],study.trade(dict(x,closeBid=2000),None,0,False,False)['net'])

    def test_no_overlapping_exposure_or_lookahead_and_no_resumption_after_unknown(self):
        a=window(0,hit(),hit(5000,5500,'yes'))
        x=window(60,hit(),hit(5000,5500,'yes',100))
        y=window(120,hit(5000,5500,'yes'))
        m=dict(makerBps=0,windows=[a,x,y],unresolved=[])
        self.assertEqual(study.replay(m,False,True)['orders'],1)
        self.assertEqual(study.replay(m,False,False)['orders'],2)
        self.assertEqual(study.replay(m,False,True)['net'],.15)
        m['windows']=[a,dict(a,time=180),dict(a,time=240)]
        m['unresolved']=[dict(x,reason='missing')]
        s=study.replay(m,False,True)
        self.assertEqual(s['orders'],1)
        self.assertIsNone(s['net'])

    def test_no_fill_if_print_through_during_delay_or_insufficient_volume(self):
        for w in [window(60,hit(q=4900)),window(60,hit(4600,5500,'no',500),hit())]:
            self.assertFalse(study.trade(w,None,0,False,True)['filled'])

