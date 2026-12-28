import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import research_loop as loop


def outcome(net=1,fills=4):
    return dict(orders=fills,fills=fills,exposed=0,unpriced=0,net=net,pricedNet=net,floor=net,
                paired=net,inventory=0,fees=0)


def item(i,net=1,stress=None):
    stats=dict(label='Base',regular=outcome(net),stress=outcome(net if stress is None else stress))
    return dict(start=i*100,end=i*100+80,closed=i*100+100,event=str(i),minutes=30,gaps=0,
                rules={'base':stats},contexts={'flow':{'base':stats}})


class Loop(unittest.TestCase):
    def test_only_recent_history_is_loaded_and_pending_tapes_are_never_evicted(self):
        state=loop.initial()
        state['active']={'fixed':{'1':{},'2':{}}}
        with tempfile.TemporaryDirectory() as td:
            paths=[]
            for i in [3,0,2,1,6,5,4]:
                path=Path(td)/f'{i}.json.gz'
                path.touch()
                paths.append(path)
            with patch.object(loop.data,'load',side_effect=lambda p:item(int(p.name[0]))):
                selected=loop.recent(paths,state,limit=3)
            self.assertEqual(sorted(x.name[0] for x in selected),list('12456'))

    def test_online_cycle_uses_reported_fees_and_keeps_real_fixtures_out_of_training(self):
        state=loop.initial()
        name='KXATPCHALLENGERMATCH-26DEC20AB'
        plan=dict(event=name,ticker=name+'-A',label='A vs B',status='active',start=3000,end=5000,
                  tour=loop.data.TOURS[0],makerBps=0,enrolled=2400)
        batch=loop.freeze(state,[item(i) for i in range(12)],{},2000,loop.revision())
        batch['fixed'][name]=plan
        final=dict(plan,status='finalized',closed=3100)
        def fake(url,**kwargs):
            if url.endswith('candlesticks'):
                return {'candlesticks':[dict(end_period_ts=t,yes_bid={'close_dollars':'.40'},
                    yes_ask={'close_dollars':'.45'},volume_fp='0') for t in (3000,3060,3120)]}
            return {'series':dict(fee_type='quadratic',fee_multiplier=1)}
        with tempfile.TemporaryDirectory() as td,patch.object(loop.data,'get',side_effect=fake), \
                patch.object(loop.data,'read_tape',return_value=[]), \
                patch.object(loop.data,'catalog',side_effect=lambda t,s:[final] if s=='settled' else []), \
                patch.object(loop.data,'ARCHIVE',Path(td)/'cache'):
            out=Path(td)/'lab'
            out.mkdir()
            loop.save(out/'state.json',state)
            for _ in range(2):
                report=loop.run(out)
                self.assertEqual(report['matches'],0)
                self.assertEqual(report['trial']['evaluated'],1)
                self.assertEqual(report['trial']['regular']['orders'],2)
                self.assertFalse(report['errors'])

    def test_batch_is_evaluated_once_and_only_when_complete(self):
        state=loop.initial()
        group=loop.freeze(state,[item(i) for i in range(10)],{},1000,'code')
        future=[item(i) for i in range(15,45)]
        group['fixed']={x['event']:dict(x,enrolled=1100) for x in future}
        with patch.object(loop,'gate',side_effect=AssertionError('early look')):
            trial=loop.review(state,future[:-1],5500)
        self.assertEqual(trial['evaluated'],29)
        self.assertFalse(state['passed'])
        loop.review(state,future,5500)
        self.assertTrue(state['passed'])
        self.assertIsNone(state['active'])
        self.assertEqual(len(state['completed']),1)

    def test_missing_match_rejects_whole_batch_after_grace_period(self):
        state=loop.initial()
        group=loop.freeze(state,[item(i) for i in range(10)],{},1000,'code')
        future=[item(i) for i in range(15,45)]
        group['fixed']={x['event']:dict(x,enrolled=1100) for x in future}
        loop.review(state,future[:-1],10*86400)
        self.assertFalse(state['passed'])
        self.assertIsNone(state['active'])
        self.assertEqual(state['completed'][0]['missing'],['44'])
        self.assertTrue(state['completed'][0]['result']['reasons'])

    def test_repeated_offline_runs_are_audited_and_never_advance_the_trial(self):
        with tempfile.TemporaryDirectory() as td,patch.object(loop.data,'get',side_effect=AssertionError('network')):
            out=Path(td)/'lab'
            with patch.object(loop.data,'ARCHIVE',Path(td)/'empty'):
                for i in range(2):
                    report=loop.run(out,offline=True)
                    self.assertEqual(report['cycle'],i+1)
                    self.assertIsNone(report['trial'])
                self.assertEqual(len((out/'history.jsonl').read_text().splitlines()),2)
                self.assertIn('Paper only',(out.parent/'Lab.html').read_text())
                self.assertTrue((out/'latest.json').is_file())
                (out/'paused').touch()
                self.assertIsNone(loop.run(out))

    def test_register_is_chronological_and_excludes_all_previously_seen_events(self):
        sample=[dict(item(i),tour='t',status='active') for i in range(1,8)]
        with patch.object(loop.data,'get',return_value={'series':{'fee_type':'quadratic','fee_multiplier':1}}), \
                patch.object(loop.data,'TOURS',('t',)),patch.object(loop.data,'catalog',return_value=sample), \
                patch.object(loop.time,'time',return_value=100):
            batch={'fixed':{}}
            loop.register(batch,{'2','3'},[])
            self.assertEqual(list(batch['fixed']),['4','5','6','7'])
            self.assertEqual(batch['fixed']['4']['makerBps'],0)

    def test_chronological_split_purges_overlap_and_holdout_cannot_train(self):
        samples=[item(i) for i in range(20)]
        samples[0]['end']=5000
        train,test=loop.split(samples)
        self.assertNotIn(samples[0],train)
        self.assertLessEqual(max(r['end'] for r in train),min(r['start'] for r in test))
        self.assertEqual(loop.learn(train),{'flow':'base'})
        for r in test:r['contexts']={}
        self.assertEqual(loop.learn(loop.split(samples)[0]),{'flow':'base'})

    def test_learning_abstains_when_results_depend_on_one_winner_or_stress_losses(self):
        self.assertEqual(loop.learn([item(i,net=15 if i==0 else -1) for i in range(10)]),{})
        self.assertEqual(loop.learn([item(i,stress=-1) for i in range(12)]),{})
        self.assertEqual(loop.learn([item(i) for i in range(2)]),{})

    def test_negative_floor_and_no_entry_cannot_be_called_a_winner(self):
        data=[item(i) for i in range(30)]
        for r in data:r['rules']['base']['regular']=outcome(0,0)
        self.assertFalse(loop.gate(data,'base',1)['passed'])
        self.assertFalse(loop.gate([item(i,-.01) for i in range(30)],'base',1)['passed'])

    def test_missing_information_cannot_win_or_be_replaced_after_the_fact(self):
        data=[item(i) for i in range(30)]
        self.assertFalse(loop.gate(data[:-1],'base',1)['passed'])
        self.assertTrue(loop.gate(data,'base',1)['passed'])
        self.assertFalse(loop.gate(data[:-1]+[data[-2]],'base',1)['passed'])
        data[-1]['rules']['base']['regular'].update(net=None,unpriced=1,floor=-5)
        self.assertFalse(loop.gate(data,'base',1)['passed'])
        self.assertIsNone(loop.stats(data,'base','regular')['net'])

    def test_stricter_repeated_test_and_stress_condition(self):
        data=[item(i,1 if i<22 else -.5) for i in range(30)]
        self.assertTrue(loop.gate(data,'base',1)['passed'])
        self.assertFalse(loop.gate(data,'base',50)['passed'])
        self.assertFalse(loop.gate([item(i,1,-1) for i in range(30)],'base',1)['passed'])

    def test_a_pending_batch_cannot_learn_from_itself_or_change_the_frozen_rule(self):
        state=loop.initial()
        history=[item(i) for i in range(15)]
        epoch=loop.freeze(state,history,{'flow':'base'},2000,'rev1')
        saved=copy.deepcopy(epoch)
        self.assertEqual(loop.freeze(state,[item(60,-1)],{},6000,'rev1'),saved)
        self.assertEqual(state['active'],saved)
        with self.assertRaises(ValueError):loop.freeze(state,history,{},6100,'rev2')

    def test_late_review_of_an_enrolled_match_is_still_out_of_sample(self):
        state=loop.initial()
        epoch=loop.freeze(state,[item(i) for i in range(12)],{},1900,'code')
        epoch['fixed']={'22':dict(item(22),enrolled=2000)}
        history,future=loop.partition([item(8),dict(item(22),enrolled=2000),item(23)],state)
        self.assertEqual([x['event'] for x in history],['8','23'])
        self.assertEqual([x['event'] for x in future],['22'])
        epoch['fixed']['22']['enrolled']=2300
        with self.assertRaises(ValueError):loop.partition([item(22)],state)

    def test_no_cherry_picking_after_data_error_or_replay(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'state.json'
            loop.save(path,{'a':1})
            with self.assertRaises(ValueError):loop.save(path,{'a':float('nan')})
            self.assertEqual(json.loads(path.read_text()),{'a':1})
