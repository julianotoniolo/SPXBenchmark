"""Frozen A/B diagnostic: trend/RS versus trend/RS plus an explicit MIT gate.

The new common stop is an experiment convention, not a replacement of MTF
baselines or the complete upstream scanner. No broker operations exist here.
"""
from collections import Counter
from datetime import date
from decimal import Decimal as D
import hashlib,json,statistics,subprocess,sys
from pathlib import Path

from experiments.compare_vcp_reference import implementation_receipt as reference_receipt
from mtf2.diagnostic import verify_freeze,performance_metrics
from mtf2.exits import observe_exit_bar
from mtf2.plans import _day,_table
from mtf2.risk import (Portfolio,Position,Reservations,RiskProfile,CostModel,
                       ONE,ZERO,BPS,_floor_capacity,decimal_value,json_default)
from mtf2.screen import Bar,_history,_finite

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'experiments/mit_trigger_worker.py'
VENDOR=ROOT/'third_party/tradermonty_vcp'
def sha(raw):return hashlib.sha256(raw).hexdigest()

def implementation_receipt():
    result=reference_receipt()
    for p in [Path(__file__).resolve(),WORKER]:result[str(p.relative_to(ROOT))]=sha(p.read_bytes())
    return result

def common_entry(symbol,identity,portfolio,*,opening_session,opening_price,stop_fraction,profile,costs,reservations):
    """Identical next-open rule for both arms, without a fabricated VCP pivot."""
    if not isinstance(portfolio,Portfolio) or not isinstance(profile,RiskProfile) or not isinstance(costs,CostModel):
        raise ValueError('Typed portfolio, profile and costs required')
    if type(opening_session) is not date or opening_session<=portfolio.as_of:
        raise ValueError('Entry must follow the observed close')
    fraction=decimal_value(stop_fraction,positive=True)
    if fraction>=1 or fraction>profile.max_stop_fraction:raise ValueError('Invalid common stop distance')
    if profile.target_r_multiple is not None:raise ValueError('This experiment has no profit target')
    security_id,issuer_id=identity['security_id'],identity['issuer_id']
    fill=costs.market_fill(opening_price,'buy');stop=fill*(ONE-fraction)
    plan={'symbol':symbol,'security_id':security_id,'issuer_id':issuer_id,'decision':'REJECTED',
          'quantity':0,'reasons':[],'opening_session':opening_session,'signal_session':portfolio.as_of,
          'opening_price':decimal_value(opening_price,positive=True),'modeled_entry_price':fill,
          'initial_stop':stop,'reference_equity':portfolio.equity,'reference_as_of':portfolio.as_of}
    if security_id in {p.security_id for p in portfolio.positions}|set(reservations.securities):plan['reasons'].append('existing_security')
    if issuer_id in {p.issuer_id for p in portfolio.positions}|set(reservations.issuers):plan['reasons'].append('existing_issuer')
    if len(portfolio.positions)+len(reservations.securities)>=profile.max_positions:plan['reasons'].append('position_count_limit')
    if any(p.pending_exit is not None or p.mark<=p.stop for p in portfolio.positions):plan['reasons'].append('unresolved_position_exit')
    if plan['reasons']:return plan
    equity=portfolio.equity
    cash=portfolio.cash-reservations.cash
    gross=equity*profile.max_gross_fraction-portfolio.gross-reservations.notional
    risk=min(equity*profile.risk_fraction,equity*profile.max_open_risk_fraction-portfolio.open_risk(costs)-reservations.risk)
    entry_unit=fill*(ONE+costs.commission_bps/BPS)
    stop_unit=costs.market_fill(stop,'sell')*(ONE-costs.commission_bps/BPS)
    risk_unit=entry_unit-stop_unit
    caps={'cash':_floor_capacity(cash-costs.fixed_fee,entry_unit),
          'gross':_floor_capacity(gross,fill),
          'weight':_floor_capacity(equity*profile.max_position_fraction,fill),
          'risk':_floor_capacity(risk-2*costs.fixed_fee,risk_unit)}
    q=min(caps.values())
    while q:
        notional=q*fill;fee=costs.fee(notional);debit=notional+fee
        loss=debit-(q*costs.market_fill(stop,'sell')-costs.fee(q*costs.market_fill(stop,'sell')))
        if debit<=cash and notional<=min(gross,equity*profile.max_position_fraction) and loss<=risk:break
        q-=1
    if not q:plan['reasons'].append('insufficient_capacity');return plan
    plan.update(decision='DRAFT_PLAN',quantity=q,notional=notional,modeled_entry_fee=fee,cash_required=debit,
                planned_stop_loss=loss,planned_loss_is_guaranteed=False,quantity_caps=caps)
    return plan

def simulate_common(histories,*,sessions,registry,signals,initial,start,end,profile,costs,stop_fraction):
    """Chronological account; current closes and exit proceeds never size entries."""
    days=list(sessions)
    if days!=sorted(set(days)) or start not in days or end not in days or days.index(start)==0:
        raise ValueError('Explicit ordered scope required')
    if initial.as_of!=days[days.index(start)-1]:raise ValueError('Initial close must be the preceding session')
    index={s:_history(tuple(histories[s]),set(days),end) for s in registry}
    state=initial
    for p in state.positions:
        if p.symbol not in registry or p.as_of not in index[p.symbol] or decimal_value(index[p.symbol][p.as_of].close)!=p.mark or p.mark<=p.stop:
            raise ValueError('Unresolved initial holding')
    report={'status':'PASS','initial_portfolio':initial,'final_portfolio':initial,'events':[],'plans':[],
            'daily_states':[{'session':initial.as_of,'cash':initial.cash,'gross':initial.gross,'equity':initial.equity,'positions':initial.positions}],
            'issues':[],'financial_orders_sent':False,'metrics':None}
    def halt(day,reason):
        report['status']='INCOMPLETE';report['issues'].append({'session':day,'reason':reason});return report
    for day in days[days.index(start):days.index(end)+1]:
        flags=signals.get(state.as_of)
        if flags is None or set(flags)!=set(registry) or any(type(x) is not bool for x in flags.values()):
            return halt(day,'unknown_prior_close_selection')
        pending=[s for s in sorted(registry) if flags[s]]
        required=set(pending)|{p.symbol for p in state.positions}
        if any(day not in index[s] for s in required):return halt(day,'missing_required_bar')
        reservations=Reservations();new=[];events=[];plans=[]
        for s in pending:
            plan=common_entry(s,registry[s],state,opening_session=day,opening_price=index[s][day].open,
                stop_fraction=stop_fraction,profile=profile,costs=costs,reservations=reservations)
            plans.append(plan);reservations=reservations.reserve(plan)
            if plan['decision']=='DRAFT_PLAN':
                p=Position(s,registry[s]['security_id'],registry[s]['issuer_id'],plan['quantity'],day,
                    plan['modeled_entry_price'],plan['modeled_entry_fee'],plan['initial_stop'],plan['modeled_entry_price'],None,None,None)
                new.append(p);events.append({'session':day,'kind':'ENTRY','symbol':s,'quantity':p.quantity,
                    'fill_price':p.entry_price,'fee':p.entry_fee,'cash_debit':plan['cash_required'],
                    'raw_open':plan['opening_price'],'initial_stop':p.stop,'signal_session':state.as_of,
                    'planned_stop_loss':plan['planned_stop_loss']})
        cash=state.cash-reservations.cash;survivors=[]
        for p in state.positions+tuple(new):
            obs=observe_exit_bar(p,index[p.symbol][day],sessions=days,profile=profile,costs=costs,trend_failed=False)
            if obs['status']!='PASS':return halt(day,'unresolved_position_execution')
            if obs['decision']=='EXIT':
                cash+=obs['cash_credit'];events.append({'session':day,'kind':'EXIT','symbol':p.symbol,'trade':obs['trade']})
            else:survivors.append(obs['new_position'])
        next_state=Portfolio(day,cash,tuple(survivors))
        expected=state.cash-sum((e['cash_debit'] for e in events if e['kind']=='ENTRY'),ZERO)+sum((e['trade']['cash_credit'] for e in events if e['kind']=='EXIT'),ZERO)
        if next_state.cash!=expected:raise ValueError('Cash conservation failed')
        state=next_state;report['final_portfolio']=state;report['events'].extend(events)
        report['plans'].append({'session':day,'plans':plans})
        report['daily_states'].append({'session':day,'cash':state.cash,'gross':state.gross,'equity':state.equity,'positions':state.positions})
    report['metrics']=performance_metrics(row['equity'] for row in report['daily_states'])
    report['diagnostics']={'entries':sum(e['kind']=='ENTRY' for e in report['events']),
        'exits':sum(e['kind']=='EXIT' for e in report['events']),
        'commissions':sum((e['fee'] if e['kind']=='ENTRY' else e['trade']['exit_fee'] for e in report['events']),ZERO),
        'average_close_exposure':statistics.mean(float(x['gross']/x['equity']) for x in report['daily_states'][1:]),
        'sessions_invested_at_close':sum(x['gross']>0 for x in report['daily_states'][1:]),
        'ending_positions':len(state.positions)}
    return report

def observe_triggers(histories,*,sessions,keys,patterns):
    implementation_receipt()
    days=list(sessions)
    if days!=sorted(set(days)) or len(keys)!=len(set(keys)):raise ValueError('Ordered calendar and unique signal keys required')
    end=max(d for d,s in keys)
    indexes={s:_history(tuple(histories[s]),set(days),end) for s in {s for _,s in keys}}
    records=[]
    for day,s in keys:
        if day not in days or days.index(day)<200:raise ValueError('Insufficient prior sessions')
        prefix=days[:days.index(day)+1]
        if any(d not in indexes[s] for d in prefix[-201:]):raise ValueError('Missing trigger/MA/formation observation')
        bars=[indexes[s][d] for d in prefix]
        def record(bar):return {'date':str(bar.session),'open':bar.open,'high':bar.high,'low':bar.low,'close':bar.close,'volume':bar.volume}
        if any(b.volume<=0 for b in bars[-121:]):raise ValueError('Unknown trigger volume')
        records.append({'key':str(day)+'|'+s,'pattern':patterns.get((day,s)),
            'prior_history':[record(b) for b in reversed(bars[-121:-1])], 'current_bar':record(bars[-1]),
            'sma50':statistics.fmean(b.close for b in bars[-50:]),'sma200':statistics.fmean(b.close for b in bars[-200:])})
    manifest_sha=sha((VENDOR/'UPSTREAM.json').read_bytes())
    proc=subprocess.run([sys.executable,'-I',str(WORKER),manifest_sha],input=json.dumps({'records':records},allow_nan=False),
                        text=True,capture_output=True,cwd=ROOT)
    if proc.returncode:raise ValueError('MIT trigger worker failed: '+proc.stderr[-2000:])
    result=json.loads(proc.stdout)['records']
    if [r['key'] for r in result]!=[r['key'] for r in records]:raise ValueError('MIT signal identities changed')
    return result

def run_frozen(path,*,expected_sha256):
    raw=Path(path).read_bytes()
    if sha(raw)!=expected_sha256:raise ValueError('Financial experiment freeze mismatch')
    spec=json.loads(raw)
    if (spec.get('schema_version')!=1 or spec.get('experiment_kind')!='mit_trend_ablation_diagnostic'
        or spec.get('common_stop_fraction')!='0.08' or spec.get('parameter_search') is not False
        or spec.get('mit_signal_rule')!='prior_valid_geometry_and_current_Breakout'
        or spec.get('out_of_sample') is not False):raise ValueError('Unsupported frozen research contract')
    if spec['implementation_sha256']!=implementation_receipt():raise ValueError('Financial code changed after freeze')
    scope,inputs,receipt=verify_freeze(spec['data_execution_freeze'],expected_sha256=spec['data_execution_sha256'])
    def checked(name):
        b=Path(spec[name]).read_bytes()
        if sha(b)!=spec[name+'_sha256']:raise ValueError('Changed frozen input: '+name)
        return json.loads(b)
    baseline=checked('baseline_result');geometry=checked('geometry_result');review=checked('graph_review')
    if baseline.get('status')!='PASS' or baseline.get('scope')!=scope or geometry.get('status')!='PASS' or geometry.get('scope')!=scope:
        raise ValueError('Prior data/diagnostic mismatch')
    if review.get('future_bars_or_returns_shown') is not False or review.get('financial_result_seen') is not False:
        raise ValueError('Pre-result graph review required')
    sessions=[_day(r['date']) for r in _table(inputs['sessions.csv'],{'date'})]
    registry=json.loads(inputs['fixture.json'])['securities'];histories={s:[] for s in registry}
    fields={'date','symbol','security_id','open','high','low','close','volume'}
    for row in _table(inputs['prices.csv'],fields):
        s=row['symbol']
        if s not in registry or row['security_id']!=registry[s]['security_id']:raise ValueError('Quote identity mismatch')
        histories[s].append(Bar(_day(row['date']),*[_finite(row[k],positive=True) for k in ('open','high','low','close','volume')]))
    if any([b.session for b in bars]!=sessions for bars in histories.values()):raise ValueError('Complete frozen panel required')
    start,end,seed=map(_day,(scope['start'],scope['end'],scope['seed']))
    dates=[d for d in sessions if seed<=d<=end]
    selection={}
    for sig in baseline['signals']:
        d=_day(sig['session'])
        if d in dates:
            selection[d]={r['symbol']:r['technical_match'] for r in sig['screen']['results']}
    if set(selection)!=set(dates) or any(set(v)!=set(registry) or any(type(x)is not bool for x in v.values()) for v in selection.values()):
        raise ValueError('Complete known M04 selections required')
    patterns={(_day(r['as_of']),r['symbol']):r['reference']['pattern'] for r in geometry['results']}
    expected={(d,s) for d in dates if d!=seed for s in registry}
    if set(patterns)!=expected:raise ValueError('Complete frozen MIT geometries required')
    keys=[(d,s) for d in dates for s in sorted(registry)]
    triggers=observe_triggers(histories,sessions=sessions,keys=keys,patterns=patterns)
    filtered={d:{} for d in dates}
    for row,(d,s) in zip(triggers,keys):filtered[d][s]=selection[d][s] and row['mit_gate']
    config=json.loads(inputs['risk_execution_research_draft.json'])
    profile=RiskProfile(**config['parameters']);costs=CostModel(**config['costs'])
    common=dict(histories=histories,sessions=sessions,registry=registry,initial=Portfolio(seed,scope['initial_cash'],()),
                start=start,end=end,profile=profile,costs=costs,stop_fraction=spec['common_stop_fraction'])
    a=simulate_common(signals=selection,**common);b=simulate_common(signals=filtered,**common)
    status='PASS' if a['status']==b['status']=='PASS' else 'INCOMPLETE'
    return {'schema_version':1,'experiment_id':spec['experiment_id'],'status':status,'scope':scope,
        'freeze_sha256':sha(raw),'implementation_sha256':implementation_receipt(),'graph_review':review,
        'arms':{'A_trend_RS':a,'B_trend_RS_MIT':b},'benchmarks':baseline['benchmarks'],
        'mit_triggers':triggers,'signal_counts':{'A_including_seed':sum(sum(v.values())for v in selection.values()),
            'B_including_seed':sum(sum(v.values())for v in filtered.values()),
            'MIT_Breakout_states_including_seed':sum(r['state']['state']=='Breakout' for r in triggers)},
        'market_backtest_performed':True,'parameter_search_performed':False,'independent_labels_available':False,
        'original_baselines_unchanged':True,'out_of_sample':False,'financial_orders_sent':False,
        'contract':spec,'limitations':['Six-symbol retrospective convenience cohort; no claim of out-of-sample validity',
            'AI chart review is not independent ground truth','Common 8% stop is specific to this new A/B experiment',
            'MIT geometry is frozen at t-1; volume/state use bar t after close; entry next open',
            'This rule is an MTF research adapter, not reproduction of the whole upstream scanner',
            'Equal budgets do not equal realized exposure or volatility; idle cash earns zero',
            'Benchmarks include ex-date receivables without reinvestment, same as original diagnostic']}

def main(argv=None):
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('spec',type=Path);p.add_argument('--expected-sha256',required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(argv)
    if args.output.exists():p.error('Refuse to overwrite any existing artifact')
    try:
        result=run_frozen(args.spec,expected_sha256=args.expected_sha256)
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2,allow_nan=False,default=json_default)+'\n')
    except (ValueError,KeyError,OSError) as e:p.error(str(e))
    return 0 if result['status']=='PASS' else 2

if __name__=='__main__':raise SystemExit(main())
