"""Manual common-risk accounts and causal MIT triggers, all on invented data."""
from copy import deepcopy
from dataclasses import replace
from datetime import date,timedelta
from decimal import Decimal as D
import csv,importlib.util,json
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch

from experiments.mit_profitability import common_entry,simulate_common,observe_triggers,run_frozen
from mtf2.risk import Portfolio,Position,RiskProfile,CostModel,Reservations
from mtf2.screen import Bar

ROOT=Path(__file__).resolve().parents[1]

class CommonAccountTests(unittest.TestCase):
    def setUp(self):
        cfg=json.loads((ROOT/'configs/risk_execution_research_draft.json').read_text())
        self.risk=RiskProfile(**cfg['parameters']);self.costs=CostModel(**cfg['costs'])
        self.days=[date(2024,1,n) for n in (2,3,4,5)]
        self.registry={'X':{'security_id':'invented:X','issuer_id':'invented:issuer:X'}}
        self.histories={'X':[Bar(self.days[0],100,101,99,100,1000),Bar(self.days[1],100,101,99,100,1000),
                             Bar(self.days[2],100,103,96,101,1000),Bar(self.days[3],90,93,89,92,1000)]}
        self.initial=Portfolio(self.days[0],'100000',())
        self.signals={d:{'X':i==0} for i,d in enumerate(self.days)}
    def plan(self,**kw):
        args=dict(opening_session=self.days[1],opening_price=100,stop_fraction='.08',profile=self.risk,costs=self.costs,reservations=Reservations())
        args.update(kw);return common_entry('X',self.registry['X'],self.initial,**args)
    def run_account(self,**kw):
        args=dict(sessions=self.days,registry=self.registry,signals=self.signals,initial=self.initial,
                  start=self.days[1],end=self.days[-1],profile=self.risk,costs=self.costs,stop_fraction='.08')
        args.update(kw);return simulate_common(self.histories,**args)
    def test_manual_quantity_stop_and_cost_inclusive_risk(self):
        p=self.plan();self.assertEqual(p['quantity'],60)
        self.assertEqual(p['modeled_entry_price'],D('100.05'));self.assertEqual(p['initial_stop'],D('92.046'))
        self.assertEqual(p['cash_required'],D('6009.003'))
        self.assertEqual(p['planned_stop_loss'],D('494.524378620'))
        self.assertLessEqual(p['planned_stop_loss'],D('500'))
    def test_entry_accepts_lower_open_without_fabricating_a_pivot(self):
        p=self.plan(opening_price=95);self.assertEqual(p['decision'],'DRAFT_PLAN')
        self.assertEqual(p['initial_stop'],p['modeled_entry_price']*D('.92'))
    def test_shared_reservation_limits_slots(self):
        first=self.plan();reserved=Reservations().reserve(first)
        identity={'security_id':'invented:Z','issuer_id':'invented:issuer:Z'}
        p=common_entry('Z',identity,self.initial,opening_session=self.days[1],opening_price=100,stop_fraction='.08',
                      profile=replace(self.risk,max_positions=1),costs=self.costs,reservations=reserved)
        self.assertEqual(p['quantity'],0);self.assertIn('position_count_limit',p['reasons'])
    def test_duplicate_identity_cannot_receive_an_addition(self):
        p=self.plan(reservations=Reservations().reserve(self.plan()))
        self.assertIn('existing_security',p['reasons']);self.assertEqual(p['quantity'],0)
    def test_invalid_common_stop_does_not_silently_change_risk(self):
        with self.assertRaises(ValueError):self.plan(stop_fraction='.09')
    def test_manual_entry_then_gap_exit_and_cash(self):
        r=self.run_account();self.assertEqual(r['status'],'PASS')
        self.assertEqual([x['kind'] for x in r['events']],['ENTRY','EXIT'])
        self.assertEqual(r['events'][-1]['trade']['fill_price'],D('89.955'))
        self.assertEqual(r['final_portfolio'].cash,D('99382.899700'))
        self.assertEqual(r['events'][-1]['trade']['net_pnl'],D('-617.100300'))
        self.assertEqual(r['final_portfolio'].positions,())
    def test_prefix_cash_conservation_and_nonnegative_balances(self):
        r=self.run_account();cash=D('100000')
        for row in r['daily_states'][1:]:
            for e in r['events']:
                if e['session']==row['session']:cash+= -e['cash_debit'] if e['kind']=='ENTRY' else e['trade']['cash_credit']
            self.assertEqual(row['cash'],cash);self.assertGreaterEqual(cash,0)
            self.assertEqual(row['equity'],cash+sum((p.quantity*p.mark for p in row['positions']),D(0)))
    def test_closing_bar_cannot_change_opening_quantity(self):
        before=self.run_account();self.histories['X'][1]=Bar(self.days[1],100,115,91,110,1000)
        after=self.run_account();self.assertEqual(before['events'][0]['quantity'],after['events'][0]['quantity'])
        self.assertNotEqual(before['events'],after['events'])
    def test_shorter_run_preserves_positions_without_forced_sale(self):
        full=self.run_account();short=self.run_account(end=self.days[2])
        self.assertEqual(short['daily_states'],full['daily_states'][:3])
        self.assertEqual(len(short['final_portfolio'].positions),1)
        self.assertEqual(len(short['events']),1)
    def test_missing_held_bar_keeps_last_committed_close(self):
        self.histories['X'].pop(2);r=self.run_account()
        self.assertEqual(r['status'],'INCOMPLETE');self.assertIsNone(r['metrics'])
        self.assertEqual(r['final_portfolio'].as_of,self.days[1])
    def test_unknown_prior_signal_cannot_become_false_or_entry(self):
        self.signals[self.days[0]]['X']=None;r=self.run_account()
        self.assertEqual(r['status'],'INCOMPLETE');self.assertEqual(r['events'],[])
    def test_same_day_exit_proceeds_do_not_fund_new_entry(self):
        self.registry['Y']={'security_id':'invented:Y','issuer_id':'invented:issuer:Y'}
        self.histories['Y']=[Bar(d,30 if i else 50,51 if not i else 31,29 if i else 49,50 if not i else 30,1000) for i,d in enumerate(self.days)]
        p=Position('Y','invented:Y','invented:issuer:Y',10,self.days[0],50,0,40,50,self.days[0],None,None)
        self.initial=Portfolio(self.days[0],100,(p,))
        for flags in self.signals.values():flags['Y']=False
        r=self.run_account(profile=replace(self.risk,risk_fraction=1,max_open_risk_fraction=1,max_position_fraction=1))
        self.assertEqual(r['status'],'PASS');self.assertFalse(any(e['kind']=='ENTRY' for e in r['events']))
        self.assertGreater(r['final_portfolio'].cash,300)
    def test_identical_signals_have_identical_account_results(self):
        self.assertEqual(self.run_account(),self.run_account(signals=deepcopy(self.signals)))
    def test_no_signals_produce_flat_cash_with_undefined_sharpe(self):
        r=self.run_account(signals={d:{'X':False} for d in self.days})
        self.assertEqual(r['metrics']['total_return'],0);self.assertIsNone(r['metrics']['sharpe'])
    def test_changed_financial_freeze_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'spec.json';p.write_text('{}')
            with self.assertRaisesRegex(ValueError,'freeze mismatch'):run_frozen(p,expected_sha256='0'*64)

class MitTriggerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);p=Path(self.temp.name)
        spec=importlib.util.spec_from_file_location('invented_mit_trigger',ROOT/'examples/synthetic/generate_vcp.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        with patch('builtins.print'):mod.generate(p)
        with (p/'sessions.csv').open() as f:self.days=[date.fromisoformat(r['date']) for r in csv.DictReader(f)]
        self.hist={'LEADER':[]}
        with (p/'panel.csv').open() as f:
            for r in csv.DictReader(f):
                if r['symbol']=='LEADER':self.hist['LEADER'].append(Bar(date.fromisoformat(r['date']),*[float(r[k])for k in ('open','high','low','close','volume')]))
        self.key=(self.days[-1],'LEADER')
    def observe(self,patterns=None,keys=None):return observe_triggers(self.hist,sessions=self.days,keys=keys or [self.key],patterns=patterns or {})
    def test_known_pattern_breakout_is_formed_on_prior_close(self):
        r=self.observe()[0];self.assertTrue(r['geometry_valid']);self.assertTrue(r['mit_gate'])
        self.assertEqual(r['geometry_as_of'],str(self.days[-2]));self.assertEqual(r['signal_as_of'],str(self.days[-1]))
        self.assertEqual(r['pivot'],97);self.assertEqual(r['state']['state'],'Breakout')
    def test_low_volume_and_extension_do_not_pass_breakout_gate(self):
        original=self.hist['LEADER'][-1]
        for bar in [replace(original,volume=100),Bar(original.session,110,111,109,110,5000)]:
            self.hist['LEADER'][-1]=bar;self.assertFalse(self.observe()[0]['mit_gate'])
    def test_reused_frozen_geometry_equals_recalculation(self):
        r=self.observe()[0]
        self.assertEqual(r,self.observe(patterns={self.key:r['pattern']})[0])
    def test_volume_coordinates_include_trigger_without_shifting_contraction_indices(self):
        for i,b in enumerate(self.hist['LEADER'][:-1]):self.hist['LEADER'][i]=replace(b,volume=1000+i)
        r=self.observe()[0];c=r['pattern']['contractions'][-1]
        prior=self.hist['LEADER'][-121:-1]
        expected=int(sum(b.volume for b in prior[c['high_idx']:c['low_idx']+1])/(c['low_idx']-c['high_idx']+1))
        self.assertEqual(r['volume']['zone_analysis']['zone_a_avg_volume'],expected)
    def test_future_bars_cannot_change_past_trigger(self):
        before=self.observe();d=self.days[-1]+timedelta(days=3);self.days.append(d);self.hist['LEADER'].append(Bar(d,1,10000,1,9999,999999))
        self.assertEqual(before,self.observe())
    def test_unknown_volume_is_rejected_before_worker(self):
        self.hist['LEADER'][-1]=replace(self.hist['LEADER'][-1],volume=0)
        with self.assertRaisesRegex(ValueError,'Unknown trigger volume'):self.observe()

if __name__=='__main__':unittest.main()
