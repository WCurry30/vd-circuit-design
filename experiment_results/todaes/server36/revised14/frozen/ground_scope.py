"""Enumerate accepted LM2904 uses and inject known unit-A pins into archived JSON postprocessing."""
import contextlib
import json
import re
from collections import Counter,defaultdict
from types import SimpleNamespace
from archive import OUT, read, write, trials, deck
from pin_replay import MAP, NetlistEngine, statements


def main():
    result=[]
    for (m,t,r,a),f,j,end in sorted(trials()):
        if a!='full' or not j['passed']:continue
        text=deck(f,end)
        links={b['spice_reference'].upper():b for b in read(f/'component_bindings.json') if b['spice_reference']}
        retrieved=read(f/'retrieved.json')
        for k,part in enumerate(statements(text)):
            if not (part[0].startswith('X') and len(part)>=7 and part[6]=='LM2904'):continue
            ref=part[0];binding=links.get(ref,{})
            uid=binding.get('physical_uid');lib=retrieved.get(uid) or {}
            paths=MAP['LM2904']
            pins={num:node for (num,_),node in zip(paths,part[1:6])}
            grounded=[pin for pin,node in pins.items() if node in ('0','GND','0V','VSS') and pin in ('1','2','3')]
            row=dict(model=m,task=t,repeat=r,reference=ref,uid=uid,input_plus=part[1],input_minus=part[2],output=part[5],
                     ground_pins=' '.join(grounded),status='unlinked',removed='')
            result.append(row)
            if not uid:continue
            assert lib['lib_id']=='LM2904'
            names={num:name for name,num in re.findall(r'\(name\s+"([^"]+)".*?\(number\s+"([^"]+)"',lib['raw_symbol_definition'],re.S)}
            assert all(names[num]==label for num,label in paths)
            row['status']='no_signal_ground'
            if not grounded:continue
            expected=defaultdict(list)
            for pin,net in pins.items():expected[net].append(uid+':'+pin)
            out=OUT/'ground_scope'/m/t/str(r)/str(k);out.mkdir(parents=True,exist_ok=True)
            (out/'unit_a.json').write_text(json.dumps(dict(nets=expected),indent=2))
            def supply(**request):
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(dict(nets=expected))))])
            engine=NetlistEngine.__new__(NetlistEngine)
            engine.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=supply)))
            with (out/'postprocessor.log').open('w') as log,contextlib.redirect_stdout(log):
                engine.translate_to_json(text,str(f/'retrieved.json'),str(out/'result.json'))
            nets=read(out/'result.json')['nets']
            removed=[pin for pin in grounded if not any(uid+':'+pin in nets.get(net,[]) for net in ('0','GND','0V','VSS'))]
            row.update(status='dropped' if removed else 'preserved',removed=' '.join(removed))
    write('ground_scope.csv',result)
    print('instances',len(result),'trials',len({(x['model'],x['task'],x['repeat']) for x in result}))
    print(Counter((x['status'],x['ground_pins']) for x in result))
    print(Counter((x['task'],x['status']) for x in result if x['ground_pins']))
    print(Counter(x['model'] for x in result if x['status']=='dropped'))

if __name__=='__main__':main()
