import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lab_data as data


def contracts(status='active'):
    return [dict(event_ticker='KXATPCHALLENGERMATCH-26DEC20AB',ticker='KXATPCHALLENGERMATCH-26DEC20AB-'+s,
                 status=status,yes_sub_title=s,market_type='binary',open_time='2026-12-20T08:00:00Z',
                 expected_expiration_time='2026-12-20T14:00:00Z',close_time='2026-12-20T11:03:00Z')
            for s in ('B','A')]


class LabInputs(unittest.TestCase):
    def test_one_side_per_match_anchor_does_not_depend_on_closing_time(self):
        pair=contracts()
        item=data.fixture(pair)
        self.assertTrue(item['ticker'].endswith('-A'))
        self.assertEqual(item['start'],int(data.timestamp('2026-12-20T11:00:00Z')))
        pair[0]['close_time']='2026-12-20T17:00:00Z'
        self.assertEqual(data.fixture(pair)['start'],item['start'])
        self.assertIsNone(data.fixture(pair[:1]))
        self.assertIsNone(data.fixture([pair[0],pair[0]]))

    def test_enrollment_cannot_move_a_late_match_into_the_future_sample(self):
        a=data.fixture(contracts())
        booked={'fixed':{}}
        now=a['start']
        data.enroll(booked,[a],now,1)
        self.assertEqual(booked['fixed'],{})
        data.enroll(booked,[a],now-60,1)
        data.enroll(booked,[dict(a,start=now+800)],now-20,1)
        self.assertEqual(booked['fixed'][a['event']]['start'],now)
        self.assertEqual(booked['fixed'][a['event']]['enrolled'],now-60)

    def test_fee_type_and_missing_data_fail_closed(self):
        self.assertEqual(data.fee(dict(fee_type='quadratic',fee_multiplier=1)),0)
        self.assertEqual(data.fee(dict(fee_type='quadratic_with_maker_fees',fee_multiplier=1)),175)
        for item in ({},dict(fee_type='flat',fee_multiplier=1),dict(fee_type='quadratic',fee_multiplier=1.5)):
            with self.assertRaises(ValueError):data.fee(item)

    def test_gaps_and_volume_disagreement_survive_and_file_is_not_overwritten(self):
        f=data.fixture(contracts('finalized'))
        start=f['start']
        candles=[dict(end_period_ts=start+60*i,yes_bid={'close_dollars':'.42'},
                      yes_ask={'close_dollars':'.47'},volume_fp=v) for i,v in [(0,'2'),(1,'3'),(2,'5')]]
        tape=[[(start+2)*1000000,4200,300,'no','id']]
        with tempfile.TemporaryDirectory() as td,patch.object(data,'read_tape',return_value=tape):
            root=Path(td)
            with patch.object(data,'get',return_value={'candlesticks':candles}):
                result=data.archive(root,f,0)
            self.assertEqual(result['windows'][0]['trades'],[[2000000,4200,300,'no','id']])
            self.assertEqual([x['reason'] for x in result['unresolved']],['Volume mismatch','Missing exit quote'])
            with patch.object(data,'get',side_effect=AssertionError('reused tape was fetched again')):
                self.assertEqual(data.archive(root,f,0),result)

    def test_clock_changes_do_not_relabel_saved_results(self):
        f=data.fixture(contracts('finalized'))
        with self.assertRaises(ValueError):data.settled(dict(f,ticker='wrong'),f)
        original=dict(f,start=f['start']-60)
        self.assertEqual(data.settled(original,f)['start'],original['start'])
