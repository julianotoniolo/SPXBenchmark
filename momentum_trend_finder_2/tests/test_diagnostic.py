"""Invented data only: benchmark economics, frozen-input integrity and metrics."""
from datetime import date
from decimal import Decimal as D
import json
import csv
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

from mtf2.diagnostic import benchmark_ledger, digest, performance_metrics, verify_freeze, _checked_file, run_frozen_diagnostic
from mtf2.risk import CostModel
from mtf2.screen import Bar


class DiagnosticAccountingTests(unittest.TestCase):
    def setUp(self):
        self.days = [date(2024, 1, n) for n in (2, 3, 4, 5)]
        self.bars = [Bar(d, 10, 10, 9, 9, 100) for d in self.days]

    def ledger(self, **changes):
        options = dict(sessions=self.days, seed=self.days[0], start=self.days[1], end=self.days[-1],
                       initial_cash='100', costs=CostModel('100', '100', '0'), dividends={self.days[2]: '1'})
        options.update(changes)
        return benchmark_ledger(self.bars, **options)

    def test_manual_integer_buy_costs_residual_and_distribution_receivable(self):
        report = self.ledger()
        self.assertEqual(report['quantity'], 9)
        self.assertEqual(report['entry_fill'], D('10.1'))
        self.assertEqual(report['entry_fee'], D('.909'))
        self.assertEqual(report['entry_slippage_cost'], D('.9'))
        self.assertEqual(report['daily_states'][1]['cash'], D('8.191'))
        self.assertEqual(report['daily_states'][2]['dividends_receivable'], D('9'))
        self.assertEqual(report['daily_states'][-1]['equity'], D('98.191'))
        self.assertEqual(report['daily_states'][-1]['gross'], D('81'))

    def test_same_day_ex_dividend_buyer_has_no_entitlement(self):
        report = self.ledger(dividends={self.days[1]: '2'})
        self.assertEqual(report['daily_states'][-1]['dividends_receivable'], 0)

    def test_missing_benchmark_session_is_not_filled(self):
        self.bars.pop(2)
        with self.assertRaisesRegex(ValueError, 'Incomplete benchmark'):
            self.ledger()

    def test_flat_equity_undefined_risk_ratios_are_null(self):
        metrics = performance_metrics([100, 100, 100])
        self.assertEqual(metrics['total_return'], 0)
        self.assertEqual(metrics['maximum_drawdown'], 0)
        self.assertIsNone(metrics['sharpe'])
        self.assertIsNone(metrics['sortino'])

    def test_seed_and_daily_drawdown_are_included(self):
        metrics = performance_metrics([100, 120, 90, 99])
        self.assertAlmostEqual(metrics['maximum_drawdown'], -.25)
        self.assertAlmostEqual(metrics['total_return'], -.01)
        self.assertEqual(metrics['evaluation_sessions'], 3)

    def test_checked_input_rejects_mutation_and_directory_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/'sample').write_bytes(b'invented')
            self.assertEqual(_checked_file(root,'sample',digest(b'invented')),b'invented')
            (root/'sample').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                _checked_file(root,'sample',digest(b'invented'))
            with self.assertRaisesRegex(ValueError,'escapes'):
                _checked_file(root,'../outside','0'*64)

    def test_execution_receipt_cannot_be_replaced_without_external_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'lock.json'; path.write_text('{}')
            sha=digest(path.read_bytes()); path.write_text('{"schema_version":1}')
            with self.assertRaisesRegex(ValueError,'Execution freeze hash mismatch'):
                verify_freeze(path,expected_sha256=sha)

    def test_observed_scope_cannot_claim_optimized_or_holdout_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for invalid in ({'optimization_performed':True}, {'out_of_sample':True}):
                scope=dict(schema_version=1,data_kind='market',optimization_performed=False,out_of_sample=False,**{})
                scope.update(invalid)
                raw=json.dumps(scope).encode();(root/'scope_freeze.json').write_bytes(raw)
                lock={'schema_version':1,'scope_file':'scope_freeze.json','scope_sha256':digest(raw),
                      'entry_uncertainty_policy':'no_entry_and_log'}
                path=root/'lock.json';path.write_text(json.dumps(lock))
                with self.assertRaisesRegex(ValueError,'limited, non-optimized'):
                    verify_freeze(path,expected_sha256=digest(path.read_bytes()))


class FrozenAdapterTests(unittest.TestCase):
    """Invented quotes exercise the observed-file interface; never market evidence."""
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('invented_adapter',root/'examples/synthetic/generate_engine.py')
        generator=importlib.util.module_from_spec(spec);spec.loader.exec_module(generator)
        from unittest.mock import patch
        with patch('builtins.print'): generator.generate(self.root)
        shutil.copyfile(self.root/'panel.csv',self.root/'prices.csv')
        self.symbols=['DECLINE','FLAT','LEADER']
        fixture=json.loads((self.root/'fixture.json').read_text())
        fixture['data_kind']='market'
        fixture['source']='INVENTED TEST QUOTES ONLY; schema test, not market evidence'
        for u in fixture['universes']:
            u['data_kind']='market';u['members'].sort(key=lambda r:r['symbol'])
            u['allocation_priority']=[r['security_id'] for r in u['members']]
        self.write('fixture.json',fixture)
        with (self.root/'panel.csv').open() as f:rows=list(csv.DictReader(f))
        with (self.root/'benchmarks.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader()
            for r in rows:
                if r['symbol']=='LEADER':
                    for s in ['SPY','QQQ']:writer.writerow(dict(r,symbol=s,security_id='synthetic:'+s))
        self.write('events.json',[])
        self.write('audit.json',{'status':'PASS_LIMITED_DIAGNOSTIC','strategy_event_free':True,
            'calendar_independently_checked':True,'economic_certification':False,'note':'Invented schema test'})
        self.write('provenance.json',{'source':'All prices invented'})
        for name in ['minervini_2013_research_draft.json','vcp_geometry_research_draft.json',
                     'risk_execution_research_draft.json','engine_synthetic_research_draft.json']:
            shutil.copyfile(root/'configs'/name,self.root/name)
        self.package={p.name:digest(p.read_bytes()) for p in (root/'mtf2').glob('*.py')}
        first=(self.root/'sessions.csv').read_text().splitlines()[1]
        self.scope={'schema_version':1,'data_kind':'market','out_of_sample':False,'optimization_performed':False,
            'diagnostic_id':'SYNTHETIC-INTERFACE-TEST','start':'2024-02-23','end':'2024-02-28',
            'seed':'2024-02-22','warmup_start':first,'symbols':self.symbols,'benchmarks':['SPY','QQQ'],
            'currency':'USD','initial_cash':'100000','benchmark_convention':'Invented test only','limitations':['Invented test only']}
        self.freeze()

    def write(self,name,value): (self.root/name).write_text(json.dumps(value))

    def freeze(self):
        names=['prices.csv','benchmarks.csv','sessions.csv','fixture.json','events.json','audit.json','provenance.json',
               'minervini_2013_research_draft.json','vcp_geometry_research_draft.json',
               'risk_execution_research_draft.json','engine_synthetic_research_draft.json']
        self.scope['files_sha256']={n:digest((self.root/n).read_bytes()) for n in names}
        self.write('scope_freeze.json',self.scope)
        lock={'schema_version':1,'scope_file':'scope_freeze.json','scope_sha256':digest((self.root/'scope_freeze.json').read_bytes()),
              'package_sha256':self.package,'code_base_commit':'synthetic-test','entry_uncertainty_policy':'no_entry_and_log'}
        self.write('lock.json',lock);self.sha=digest((self.root/'lock.json').read_bytes())

    def run_adapter(self):
        return run_frozen_diagnostic(self.root/'lock.json',expected_sha256=self.sha)

    def test_adapter_preserves_manual_engine_cash_ledger(self):
        r=self.run_adapter()
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(r['events'][0]['quantity'],73)
        self.assertEqual(r['final_portfolio'].cash,D('99723.31162225'))
        self.assertEqual(r['metrics']['evaluation_sessions'],4)
        self.assertEqual(set(r['benchmarks']),{'SPY','QQQ'})
        self.assertFalse(r['original_baseline_reproduction'])

    def test_unfrozen_price_change_is_rejected_before_core(self):
        with (self.root/'prices.csv').open('a') as f:f.write('\n')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):self.run_adapter()

    def test_changed_running_package_is_rejected(self):
        self.package['engine.py']='0'*64;self.freeze()
        with self.assertRaisesRegex(ValueError,'Running code differs'):self.run_adapter()

    def test_strategy_event_is_rejected_even_if_hashes_are_consistent(self):
        self.write('events.json',[{'symbol':'LEADER','kind':'splits','date':'2024-02-23'}]);self.freeze()
        with self.assertRaisesRegex(ValueError,'Unmodeled corporate event'):self.run_adapter()

    def test_missing_full_panel_session_is_rejected_even_with_new_hash(self):
        path=self.root/'prices.csv';lines=path.read_text().splitlines();path.write_text('\n'.join(lines[:-1])+'\n');self.freeze()
        with self.assertRaisesRegex(ValueError,'Missing, duplicate or unordered'):self.run_adapter()

    def test_benchmark_split_is_rejected(self):
        self.write('events.json',[{'symbol':'SPY','kind':'splits','date':'2024-02-23'}]);self.freeze()
        with self.assertRaisesRegex(ValueError,'Unmodeled corporate event'):self.run_adapter()

    def test_duplicate_distribution_is_rejected(self):
        e={'symbol':'QQQ','kind':'dividends','date':'2024-02-26','amount':1}
        self.write('events.json',[e,e]);self.freeze()
        with self.assertRaisesRegex(ValueError,'Duplicate distribution'):self.run_adapter()

    def test_changed_allocation_order_is_rejected(self):
        value=json.loads((self.root/'fixture.json').read_text())
        value['universes'][0]['allocation_priority'].reverse();self.write('fixture.json',value);self.freeze()
        with self.assertRaisesRegex(ValueError,'Frozen cohort/priority/currency changed'):self.run_adapter()

    def test_unknown_vcp_cannot_produce_entry_even_when_incomplete_scan_continues(self):
        from unittest.mock import patch
        from mtf2 import engine
        original=engine.scan_universe_setups
        def unknown(*args,**kwargs):
            signal=original(*args,**kwargs)
            signal['status']='INCOMPLETE'
            for row in signal['results']:
                row['entry_candidate']=None;row['vcp']['status']='INCOMPLETE'
            return signal
        with patch('mtf2.engine.scan_universe_setups',side_effect=unknown):r=self.run_adapter()
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(r['events'],[])
        self.assertEqual(len(r['unresolved_setup_observations']),5)
        self.assertEqual(r['final_portfolio'].cash,D('100000'))

    def test_unknown_cross_sectional_trend_data_still_halts(self):
        from unittest.mock import patch
        from mtf2 import engine
        original=engine.scan_universe_setups
        def incomplete(*args,**kwargs):
            signal=original(*args,**kwargs)
            signal['status']='INCOMPLETE';signal['trend_screen']['status']='INCOMPLETE'
            return signal
        with patch('mtf2.engine.scan_universe_setups',side_effect=incomplete):r=self.run_adapter()
        self.assertEqual(r['status'],'INCOMPLETE')
        self.assertIsNone(r['metrics'])
        self.assertIsNone(r['benchmarks'])
