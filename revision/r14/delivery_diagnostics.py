"""Inspect physical mappings and test-load sensitivity in accepted archived designs."""
import re,json
from collections import Counter
from archive import OUT,read,trials,deck,write,CASES
from interface_audit import simulate,statements


def metrics(folder):
    return [c['result']['measured'] for c in read(folder/'joint_evaluation.json')['numerical']['checks']]


def main():
    loads=[];pins=[]
    for (m,t,r,a),f,j,end in trials():
        if not j['passed']:continue
        text=deck(f,end);rows=statements(text)
        common=dict(model=m,task=t,repeat=r,arm=a)
        if a=='full':
            bindings={b['spice_reference'].upper():b['physical_uid'] for b in read(f/'component_bindings.json') if b['spice_reference']}
            objects=read(f/'retrieved.json')
            for x in rows:
                if x[0][0] not in 'DQMX':continue
                uid=bindings.get(x[0]);part=objects.get(uid) or {};name=part.get('lib_id','')
                names=re.findall(r'\(name\s+"([^"]+)".*?\(number\s+"([^"]+)"',part.get('raw_symbol_definition',''),re.S)
                count={'D':2,'M':4,'X':5,'Q':3}[x[0][0]]
                if len(x)<count+2:continue
                model=x[count+1]
                status='no_binding' if not name else 'insufficient_pins' if len(names)<count else 'model_differs' if name.upper()!=model.upper() else 'same_name'
                pins.append(dict(**common,reference=x[0],uid=uid,library=name,physical=json.dumps(names),spice_model=model,spice_nodes=' '.join(x[1:count+1]),status=status))
        if not any('RLOAD' in c['condition'].get('resistances',{}) for c in CASES[t]['checks']):continue
        devices=[x for x in rows if x[0].startswith('R') and set(x[1:3])=={'OUT','0'}]
        extra=[x[0] for x in devices if x[0]!='RLOAD']
        row=dict(**common,branches=len(devices),devices=json.dumps(devices),old='',only_rload='',outcome='unchanged')
        loads.append(row)
        if not extra:continue
        assert any(x[0]=='RLOAD' for x in devices)
        trial=OUT/'load_probe'/m/t/str(r)/a
        clean=''.join(line for line in text.splitlines(keepends=True) if not line.split() or line.split()[0].upper() not in extra)
        assert statements(clean)==[x for x in rows if x[0] not in extra]
        assert simulate(text,t,trial/'before').passed
        ev=simulate(clean,t,trial/'after')
        row.update(old=metrics(trial/'before'),only_rload=metrics(trial/'after'),outcome='pass' if ev.passed else ev.failure_stage)
    write('load_probe.csv',loads);write('symbol_ports.csv',pins)
    print('load',len(loads),Counter((x['arm'],x['outcome']) for x in loads))
    print('ports',len(pins),Counter((x['library'],x['spice_model'],x['status']) for x in pins))

if __name__=='__main__':main()
