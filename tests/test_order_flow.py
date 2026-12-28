import json
import subprocess
import unittest

import fill_risk as risk


def example(i):
    kind=risk.CLASSES[i%3]
    outcome=dict(kind=kind,net=[0, .15, -.31][i%3])
    return dict(event=str(i//3),time=i*60,bid=4200,ask=4500,prior=[4300,4400],
                flow=[[0,0,0],[90,90,200],[97,0,121]][i%3],regular=outcome,stress=outcome)


class OrderFlow(unittest.TestCase):
    def test_only_earlier_reconciled_prints_with_five_seconds_of_margin(self):
        js="""const rows=require('./risk_rows.cjs');
        const quote={ticker:'m',bid:4200,ask:4500,closeBid:4200,closeAsk:4500,trades:[]};
        const prev={...quote,time:0,trades:[[0,4200,5501,'no','a'],[9000,4600,103,'yes','b'],
          [30000,4300,100,'no','c'],[54999999,4100,99,'no','d'],[55000000,4500,90000,'yes','e']]};
        const current={...quote,time:60,trades:[[100,4500,1000000,'yes','f']]};
        const later={...quote,time:120,reason:'unknown'};
        const m={event:'ev',makerBps:0,windows:[prev,current,{...quote,time:180}],unresolved:[later]};
        console.log(JSON.stringify(rows(m)))"""
        rows=json.loads(subprocess.check_output([risk.NODE,'-e',js],cwd=risk.ROOT,text=True))
        self.assertIsNone(rows[0]['flow'])
        self.assertEqual(rows[1]['flow'],[56,1.03,58.03])
        self.assertIsNone(rows[2]['regular'])
        self.assertEqual(rows[2]['flow'],[0,10000,10000])
        self.assertIsNone(rows[3]['flow'])

    def test_flow_is_symmetric_and_no_prints_differ_from_no_tape(self):
        a=example(2)
        b=dict(a,bid=5500,ask=5800,prior=[5600,5700],flow=[0,97,121])
        self.assertEqual(risk.features(a,True),risk.features(b,True))
        self.assertEqual(len(risk.features(example(0),True)),8)
        self.assertIsNone(risk.features(dict(a,flow=None),True))
        self.assertEqual(len(risk.features(dict(a,flow=None))),5)

    def test_matched_opportunities_and_no_refitting_on_outcomes(self):
        train=[example(i) for i in range(90)]
        check=[example(i) for i in range(90,120)]
        check[0]['flow']=None
        check[1]['regular']=None
        comparison=risk.flow_comparison(train,check)
        self.assertEqual(comparison['skipped'],1)
        for key in ('quotes','flow'):
            report=comparison[key]
            self.assertEqual(report['metrics']['regular']['n'],28)
            self.assertEqual(report['metrics']['stress']['n'],29)
        self.assertLess(comparison['flow']['metrics']['regular']['logLoss'],
                        comparison['quotes']['metrics']['regular']['logLoss'])
        self.assertIsNone(comparison['flow']['selected']['regular']['net'])
        self.assertEqual(comparison['flow']['selected']['regular']['unknown'],1)
        self.assertEqual(comparison['byMatch']['stress']['better'],10)
        for row in check:
            if row['regular'] is not None:row['regular']=dict(kind='none',net=0)
        revised=risk.flow_comparison(train,check)
        for key in ('quotes','flow'):
            self.assertEqual(comparison[key]['models'],revised[key]['models'])
            self.assertEqual(comparison[key]['metrics']['regular']['expected'],
                             revised[key]['metrics']['regular']['expected'])

    def test_flow_study_refuses_overlap_and_handles_sparse_data(self):
        r=example(0)
        with self.assertRaises(ValueError):
            risk.flow_comparison([r],[r])
        with self.assertRaises(ValueError):
            risk.flow_comparison([r],[dict(r,flow=None)])
        with self.assertRaises(ValueError):
            risk.flow_comparison([r],[dict(r,time=59,event='later')])
        report=risk.flow_comparison([],[])
        self.assertIsNone(report['flow']['metrics']['regular'])
        self.assertEqual(report['byMatch']['regular']['matches'],0)

    def test_default_forecasts_never_need_trade_history(self):
        train=[example(i) for i in range(90)]
        model=risk.fit(train,'regular')
        self.assertEqual(risk.predict(model,example(1)),risk.predict(model,dict(example(1),flow=None)))
        self.assertEqual(len(model['weights'][0]),5)
