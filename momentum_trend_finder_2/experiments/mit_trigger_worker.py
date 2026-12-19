"""Observe today's MIT state against yesterday's frozen geometry, offline only."""
import hashlib,json
from pathlib import Path
import socket,sys

def main():
    vendor=Path(__file__).resolve().parents[1]/'third_party/tradermonty_vcp'
    raw=(vendor/'UPSTREAM.json').read_bytes()
    if len(sys.argv)!=2 or hashlib.sha256(raw).hexdigest()!=sys.argv[1]:
        raise ValueError('Changed MIT manifest')
    manifest=json.loads(raw)
    for item in manifest['files']:
        path=(vendor/item['local_path']).resolve()
        if not path.is_relative_to(vendor) or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:
            raise ValueError('Changed MIT source')
    def offline(*args,**kwargs):raise RuntimeError('Network disabled in this experiment')
    socket.socket=offline;socket.create_connection=offline
    sys.path.insert(0,str(vendor/'upstream'))
    from calculators.vcp_pattern_calculator import calculate_vcp_pattern
    from calculators.volume_pattern_calculator import calculate_volume_pattern
    from calculators.execution_state import compute_execution_state
    out=[]
    for row in json.loads(sys.stdin.read())['records']:
        pattern=row.get('pattern')
        if pattern is None:pattern=calculate_vcp_pattern(row['prior_history'])
        # Adding the new bar to 120 previous bars preserves chronological
        # contraction indices; using a shifted 120-bar volume frame would not.
        volume=calculate_volume_pattern([row['current_bar']]+row['prior_history'],
            pivot_price=pattern.get('pivot_price'),contractions=pattern.get('contractions'))
        pivot=pattern.get('pivot_price');price=row['current_bar']['close']
        low=(pattern.get('contractions') or [{}])[-1].get('low_price')
        state=(compute_execution_state((price/pivot-1)*100,price,row['sma50'],row['sma200'],
                (price/row['sma200']-1)*100,low,volume.get('breakout_volume_detected',False))
                if pivot else {'state':'UNAVAILABLE','reasons':['No frozen pivot']})
        passed=pattern.get('valid_vcp') is True and state['state']=='Breakout' and volume.get('breakout_volume_detected') is True
        out.append({'key':row['key'],'geometry_as_of':row['prior_history'][0]['date'],
            'signal_as_of':row['current_bar']['date'],'geometry_valid':pattern.get('valid_vcp'),
            'pivot':pivot,'pattern':pattern,'volume':volume,'state':state,'mit_gate':passed})
    print(json.dumps({'records':out},allow_nan=False))

if __name__=='__main__':main()
