"""Trace approved SPICE ports through the archived JSON postprocessor, before KiCad."""
import sys,re,json,contextlib
from types import SimpleNamespace
from collections import defaultdict
from archive import ROOT,OUT,CASES,read,write,deck,trials
sys.path.insert(0,str(ROOT/'revision/r14/development'))
from netlist_engine import NetlistEngine
from revision_spec import statements
from unified_benchmark import evaluate_candidate

# Published simulator order and KiCad symbol names. Use amplifier unit A.
MAP={'LM2904': [('3','+'),('2','-'),('8','V+'),('4','V-'),('1','~')],
     '1N4733A':[('2','A'),('1','K')], 'R':[('1','~'),('2','~')]}


def run():
    report=[]
    for (m,t,r,a),f,j,end in sorted(trials()):
        if (m,a)!=('v4','full') or t not in ('eda_005','eda_207') or not j['passed']:continue
        out=OUT/'ports'/t/str(r);out.mkdir(parents=True,exist_ok=True)
        text=deck(f,end);retrieved=read(f/'retrieved.json')
        refs={x['spice_reference']:x['physical_uid'] for x in read(f/'component_bindings.json')}
        expected=defaultdict(list); devices=[]; fixture=[]
        for row in statements(text):
            ref=row[0]
            if ref.startswith('V') or ref=='RLOAD':fixture.append(row);continue
            uid=refs[ref];part=retrieved[uid];lib=part['lib_id']
            pins=MAP[lib]
            names={num:name for name,num in re.findall(r'\(name\s+"([^"]+)".*?\(number\s+"([^"]+)"',part['raw_symbol_definition'],re.S)}
            assert all(names[num]==label for num,label in pins),(uid,lib,names)
            assert len(row)==2+len(pins) and (lib=='R' or lib==row[-1])
            indices=[uid+':'+num for num,_ in pins]
            for net,pin in zip(row[1:-1],indices):expected[net].append(pin)
            devices.append([ref,indices,row[-1]])
        (out/'expected.json').write_text(json.dumps(dict(nets=expected,devices=devices,fixture=fixture),indent=2))
        def answer(**request):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'nets':expected})))])
        engine=NetlistEngine.__new__(NetlistEngine)
        engine.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=answer)))
        with (out/'postprocessor.log').open('w') as stream,contextlib.redirect_stdout(stream):
            engine.translate_to_json(text,str(f/'retrieved.json'),str(out/'observed.json'))
        for stage,nets in [('expected',expected),('postprocessor',read(out/'observed.json')['nets'])]:
            inverse={pin:net for net,pins in nets.items() for pin in pins}
            missing=[pin for net,pins in expected.items() for pin in pins if inverse.get(pin)!=net]
            result=[]; status='incomplete'
            if not missing:
                resolved=[[ref,*[inverse[p] for p in pins],value] for ref,pins,value in devices]
                path=out/(stage+'.cir')
                path.write_text('* pin replay with archived testbench\n'+'\n'.join(' '.join(x) for x in fixture+resolved)+'\n.end\n')
                ev=evaluate_candidate(path,CASES[t],out/stage)
                status='pass' if ev.passed else ev.failure_stage
                joint=read(out/stage/'joint_evaluation.json')
                result=[x['result']['measured'] for x in joint['numerical']['checks']]
                orig=read(f/('attempt_'+str(end['attempt']))/'evaluation/joint_evaluation.json')
                saved=[x['result']['measured'] for x in orig['numerical']['checks']]
                assert status=='pass' and len(result)==len(saved) and all(abs(x-y)<1e-6 for x,y in zip(result,saved))
            report.append(dict(task=t,repeat=r,stage=stage,mismatch=' '.join(missing),status=status,metrics=str(result),
                               fixture=' '.join(x[0] for x in fixture),parallel_loads=sum(x[0].startswith('R') and set(x[1:3])=={'OUT','0'} for x in statements(text))))
    assert len(report)==12
    write('pin_trace.csv',report)
    print([(x['task'],x['repeat'],x['mismatch'],x['status']) for x in report if x['stage']=='postprocessor'])

if __name__=='__main__':run()
