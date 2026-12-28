"""Verify that the public trade archive cannot conflate missing data with no fills."""
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from database import session, put
import markets
import research


def trade(key,stamp='2026-01-01T00:00:02.123456Z',side='yes',quantity='2.25'):
    return dict(trade_id=key,created_time=stamp,ticker='KXATPMATCH-M-A',count_fp=quantity,
                yes_price_dollars='0.4800',no_price_dollars='0.5200',is_block_trade=False,
                taker_book_side='bid' if side=='yes' else 'ask',taker_outcome_side=side)


class PublicTrades(unittest.TestCase):
    def test_only_consecutive_minutes_with_reconciled_trade_size_are_used(self):
        with tempfile.TemporaryDirectory() as td:
            data={'T':dict(label='A vs B',data=[
                [60,.44,.49,0],[120,.45,.48,2.25],[180,.46,.48,0],
                [240,.46,.47,10],[360,.5,.55,0],[420,.47,.54,0]])}
            trades=[[61000001,4500,225,'no','first'],[180000000,4700,1,'yes','boundary']]
            doc=dict(ticker='T',start=60,end=360,trades=trades)
            path=Path(td)/'T.json.gz'
            path.write_bytes(gzip.compress(json.dumps(doc).encode()))
            result=research.paper_input(data,path.parent)
            self.assertEqual([w['time'] for w in result['windows']],[60,120])
            self.assertEqual(result['windows'][0]['trades'],[[1000001,4500,225,'no','first']])
            self.assertEqual(result['windows'][1]['trades'],[])
            self.assertEqual(result['windows'][0]['closeBid'],4500)
            self.assertEqual(result['windows'][0]['ask'],4900)
            self.assertEqual(result['mismatch'],1)
            self.assertEqual(result['missing'],1)
            self.assertEqual(result['gaps'],2)
            self.assertEqual([(w['time'],w['reason']) for w in result['unresolved']],
                             [(180,'Volume mismatch'),(240,'Missing exit quote'),
                              (360,'Missing trade coverage'),(420,'Missing exit quote')])
            self.assertEqual(result['unresolved'][-1]['bid'],4700)

    def test_paginated_tape_keeps_microseconds_direction_and_unique_trades(self):
        pages={'':dict(cursor='second',trades=[trade('1'),trade('2',side='no')]),
               'second':dict(cursor='',trades=[trade('1'),dict(trade('3'),is_block_trade=True)])}
        result=markets.read_tape('KXATPMATCH-M-A',1767225600,1767225660,
                                 lambda url,**kw:pages[kw.get('cursor','')])
        self.assertEqual(result,[[1767225602123456,4800,225,'yes','1'],
                                 [1767225602123456,4800,225,'no','2']])

    def test_duplicate_cursor_and_conflicting_trade_fail_closed(self):
        for data in [dict(cursor='stuck',trades=[]),dict(cursor='',trades=[trade('1'),trade('1',side='no')]),
                     dict(cursor='',trades=[dict(trade('1'),ticker='OTHER')]),
                     dict(cursor='',trades=[dict(trade('1'),taker_book_side='ask')])]:
            with self.assertRaises(ValueError):
                markets.read_tape('KXATPMATCH-M-A',1767225600,1767225660,lambda url,**kw:data)

    def test_collector_writes_complete_data_and_reuses_it(self):
        with tempfile.TemporaryDirectory() as td,session(Path(td)/'test.sqlite3') as db:
            put(db,'candles',[(str(i),'KXATPMATCH-M-A',1767225600+60*i,.48,.51,2.25,'A vs B') for i in [0,1]])
            def pages(url,**kw):
                return dict(cursor='',trades=[trade('1')])
            markets.collect_tapes(db,Path(td),pages)
            path=Path(td)/'KXATPMATCH-M-A.json.gz'
            doc=json.loads(gzip.decompress(path.read_bytes()))
            self.assertEqual(doc['start'],1767225600)
            self.assertEqual(doc['end'],1767225660)
            self.assertEqual(doc['trades'][0][2],225)
            markets.collect_tapes(db,Path(td),lambda *a,**kw:self.fail('Unexpected refetch'))
