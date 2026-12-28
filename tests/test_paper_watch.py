import subprocess
import tempfile
import gzip
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import paper_watch as watch
import research_loop as loop


class PaperWatch(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out=Path(temp.name)
        self.rows=[]
        for i in range(30):
            s=dict(orders=4,fills=4,unpriced=0,exposed=0,fees=0,paired=1,inventory=0,
                   floor=1,pricedNet=1)
            self.rows.append(dict(event=str(i),ticker=str(i),start=100+i,end=200+i,enrolled=2,
                                  rules={'depth':dict(regular=s,stress=s)}))
        batch=dict(rule='depth',number=1,revision=loop.revision(),model={},created=1,
                   fixed={r['event']:r for r in self.rows},missing=[],finished=300,
                   result=loop.gate(self.rows,'depth',1))
        self.state=dict(passed=True,active=None,completed=[batch])
        self.save()

    def save(self):
        loop.save(self.out/'state.json',self.state)

    def test_silent_while_unresolved_or_negative_even_with_positive_priced_subset(self):
        with patch.object(watch,'notify',side_effect=AssertionError('early alert')):
            for value in (False,None):
                self.state['passed']=value
                self.save()
                self.assertFalse(watch.check(self.out))
            self.state['passed']=True
            for field,value in [('missing',['1']),('revision','updated'),('fixed',{})]:
                b=self.state['completed'][0]
                old=b[field]
                b[field]=value
                self.save()
                self.assertFalse(watch.check(self.out))
                b[field]=old

    def test_replays_original_matches_and_notifies_only_once(self):
        with patch.object(loop,'evaluate',return_value=self.rows) as replay,patch.object(watch,'notify') as alert:
            self.assertTrue(watch.check(self.out))
            self.assertFalse(watch.check(self.out))
            alert.assert_called_once()
            replay.assert_called_once()
            self.assertEqual(len(replay.call_args.args[0]),30)
            self.assertIn('Paper',alert.call_args.args[0])

    def test_alert_is_blocked_by_inconsistent_tapes_or_a_failed_stress_test(self):
        with patch.object(loop,'evaluate',return_value=self.rows),patch.object(watch,'notify') as alert:
            self.rows[0]['rules']['depth']['stress']['unpriced']=1
            self.assertFalse(watch.check(self.out))
            self.rows[0]['rules']['depth']['stress']['unpriced']=0
            self.rows[0]['start']=1
            self.assertFalse(watch.check(self.out))
            alert.assert_not_called()

    def test_failure_to_display_retries_later(self):
        with patch.object(loop,'evaluate',return_value=self.rows),patch.object(watch,'notify',
                side_effect=[subprocess.CalledProcessError(1,'local'),None]):
            self.assertFalse(watch.check(self.out))
            self.assertTrue(watch.check(self.out))

    def test_signed_off_tapes_replay_from_disk_with_frozen_node_engine(self):
        fixed={}
        for i in range(30):
            event='MOCK-'+str(i)
            plan=dict(event=event,ticker=event+'-A',label='Test only',start=1000+i*600,end=1300+i*600,
                      makerBps=0,enrolled=2)
            fixed[event]=plan
            windows=[dict(time=plan['start']+60*j,ticker=plan['ticker'],bid=4600,ask=5100,
                          closeBid=4600,closeAsk=5100,
                          trades=[[3000000,4600,15000,'no','a'],[5000000,5100,15000,'yes','b']])
                     for j in range(5)]
            m=dict(plan,windows=windows,unresolved=[],status='finalized')
            (self.out/(event+'.json.gz')).write_bytes(gzip.compress(json.dumps(m).encode()))
        state=loop.initial()
        state['active']=dict(rule='depth',label='Test',number=1,revision=loop.revision(),
                             created=1,model={},fixed=fixed)
        rows=loop.evaluate(sorted(self.out.glob('*.json.gz')),{})
        loop.review(state,rows,25000)
        self.assertTrue(state['passed'])
        loop.save(self.out/'state.json',state)
        with patch.object(loop.data,'ARCHIVE',self.out),patch.object(watch,'notify') as alert:
            self.assertTrue(watch.check(self.out))
            self.assertFalse(watch.check(self.out))
            alert.assert_called_once()

