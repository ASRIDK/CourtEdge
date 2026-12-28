import unittest
import json
import subprocess
from pathlib import Path
import tempfile
import fill_risk as r


def signal(t,i=0):
    return dict(time=t,bid=4100-i*100,ask=4400,prior=[4000,4300],
                event=str(t//1000),regular=dict(kind=r.CLASSES[i%3],net=[0,.15,-.31][i%3]),
                stress=dict(kind=r.CLASSES[i%3],net=[0,.1,-.38][i%3]))


class Risk(unittest.TestCase):
    def test_streaming_window_obeys_same_gap_boundary_as_offline_review(self):
        state=r.BookHistory()
        a=[]
        for i in range(310):
            x=dict(receivedMs=i*500,yes=[[4300,1000]],no=[[5300,700]])
            if i==140:x['gap']='Connection lost'
            a.append(x)
            self.assertEqual(state.append(x),r.live_input(a,i))
        self.assertLessEqual(len(state.rows),125)

    def test_clock_reversal_resets_forecast_window(self):
        state=r.BookHistory()
        for t in (0,10000,30000,60000,58000,62000):
            candidate=state.append(dict(receivedMs=t,yes=[[4300,1000]],no=[[5300,700]]))
        self.assertIsNone(candidate)

    def test_unknown_model_or_clock_step_never_creates_a_live_signal(self):
        signal1=dict(receivedMs=1000,yes=[[4300,1000]],no=[[5300,700]])
        observations=[signal1,dict(signal1,receivedMs=2000,gap='Clock discontinuity'),dict(signal1,receivedMs=61000)]
        self.assertIsNone(r.live_input(observations,2))
        self.assertFalse(r.forecast({'regular':None,'stress':None},signal(0))['eligible'])

    def test_features_are_identical_on_both_sides_and_cannot_see_exits(self):
        x=signal(100)
        mirror=dict(x,bid=5600,ask=5900,prior=[5700,6000],regular=None,stress=None)
        self.assertEqual(r.features(x),r.features(mirror))
        self.assertIsNone(r.features(dict(x,prior=None)))
        self.assertIsNone(r.features(dict(x,ask=4200)))

    def test_predictor_does_not_use_realized_results_and_probabilities_sum_to_one(self):
        data=[signal(i*1000,i%3) for i in range(90)]
        model=r.fit(data,'regular')
        prob=r.predict(model,signal(1))
        self.assertAlmostEqual(sum(prob['prob'].values()),1)
        self.assertEqual(prob,r.predict(json.loads(json.dumps(model)),dict(signal(1),regular=None)))
        self.assertLess(r.metrics(data,model)['logLoss'],r.metrics(data,model)['priorLogLoss'])
        self.assertIsNone(r.fit(data[:3],'regular'))

    def test_changed_future_returns_cannot_retrain_the_model(self):
        data=[signal(i*1000,i%3) for i in range(120)]
        a=r.study(data[:90],data[90:])
        for row in data[90:]:row['regular']['net']=-10
        b=r.study(data[:90],data[90:])
        self.assertEqual(a['models'],b['models'])
        self.assertEqual([x['forecast'] for x in a['predictions']],[x['forecast'] for x in b['predictions']])

    def test_unknown_labels_remain_in_decision_set_and_stop_the_match(self):
        rows=[dict(signal(i),forecast={'eligible':True}) for i in range(3)]
        rows[1]['regular']=None
        s=r.policy(rows,'regular')
        self.assertEqual(s['orders'],2)
        self.assertIsNone(s['net'])
        self.assertEqual(s['unknown'],1)
        self.assertEqual(s['pricedNet'],0)

    def test_both_cost_scenarios_must_pass_and_unsupported_prices_abstain(self):
        data=[signal(i*1000,i%3) for i in range(90)]
        model=r.fit(data,'regular')
        model['payoff']['paired']=10
        stress=dict(model,payoff={**model['payoff'],'paired':0})
        self.assertFalse(r.forecast(dict(regular=model,stress=stress),signal(0,1))['eligible'])
        self.assertFalse(r.forecast(dict(regular=model,stress=model),dict(signal(0),ask=9400))['eligible'])

    def test_raw_label_does_not_change_with_an_unrelated_future_print(self):
        node="""const fn=require('./risk_rows.cjs');
        const w={ticker:'m',bid:4200,ask:4500,closeBid:4100,closeAsk:4600,trades:[[2e6,4200,12000,'no','a']]};
        const m={event:'ev',makerBps:0,windows:[{...w,time:0},{...w,time:60}],
          unresolved:[{time:120,bid:4200,ask:4500,reason:'Missing exit quote'}]};
        console.log(JSON.stringify(fn(m)))"""
        rows=json.loads(subprocess.check_output([r.NODE,'-e',node],cwd=r.ROOT))
        self.assertEqual(rows[1]['prior'],[4200,4500])
        self.assertEqual(rows[1]['regular']['kind'],'exposed')
        self.assertIsNone(rows[2]['stress'])
        self.assertEqual(len(rows),3)

    def test_live_forecast_uses_only_books_available_at_the_decision(self):
        a=dict(receivedMs=1000,yes=[[4300,1000]],no=[[5300,700]])
        b=dict(a,receivedMs=61000)
        after=dict(a,receivedMs=61001,yes=[[3800,500]])
        self.assertEqual(r.live_input([a,b,after],1)['prior'],[4300,4700])
        self.assertIsNone(r.live_input([dict(a,gap='error'),b],1))
        self.assertIsNone(r.live_input([a,dict(b,receivedMs=65000)],1))
        self.assertIsNone(r.live_input([a,dict(b,receivedMs=60999)],1))

