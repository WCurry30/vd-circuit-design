"""Exercise the existing sandbox and evaluator with archived AnalogCoder outputs, offline."""
import json,sys,re
from collections import Counter
from archive import ROOT,OUT,CASES,read,write,trials,deck
from comparison_inputs import feedback_message
sys.path.insert(0,str(ROOT/'revision/r14/development'))
from generation_adapters import AnalogCoderSharedAdapter,NodeManifest,_extract_code,_run_pyspice_export
from unified_benchmark import evaluate_candidate
BASE=ROOT/'experiments'
FORMAL=read(BASE/'formal_manifest.json')
# A deliberately small, parameterized passive cell. No simulator directives or task values.
CELL='''def resistor_pair(circuit, ref1, ref2, a, b, c, r1, r2):
    if len({str(x).upper() for x in (a,b,c)}) != 3 or str(ref1).upper()==str(ref2).upper():
        raise ValueError("resistor_pair needs three distinct nodes and two distinct references")
    circuit.R(ref1, a, b, r1)
    circuit.R(ref2, c, b, r2)
'''


class Feedback(AnalogCoderSharedAdapter):
    def start(self,case,reuse):
        self.case=case
        self.reuse=reuse
        self.manifest=NodeManifest(**case['checks'][0]['nodes'])
        interface=case['interface']+'\nPublic topology acceptance scope:\n'+FORMAL['public_topology_scope'][case['topology']]
        text=self._prompt(case['user_requirement'],interface,self.manifest.input)
        if reuse:
            text=text.replace('6. Avoid using subcircuits.', '6. You may use the supplied reusable cell below. Call it directly without redefining it. Do not add local .subckt directives.\n'+CELL)
            assert CELL in text
        return [{'role':'system','content':'You are an analog integrated circuits expert.'},{'role':'user','content':text}]

    def advance(self,messages,answer,n,folder):
        if not 1<=n<=self.max_calls:raise ValueError('outside generation budget')
        folder.mkdir(exist_ok=True,parents=True)
        try:
            code=_extract_code(answer,'(?:python|pyspice)')
            source,error=_run_pyspice_export((CELL if self.reuse else '')+code,folder/'sandbox',timeout_seconds=self.timeout_seconds)
        except ValueError as exc:
            source,error=None,str(exc)
        ev=None
        if error:
            if 'bwrap:' in error or 'sandbox execution failed' in error:raise RuntimeError(error)
            detail=re.sub(r'/(?:home|Users|tmp|private)/\S+','[artifact]',error)
            user={'role':'user','content':'The previous Python code failed to execute: '+detail+'. Rewrite the complete corrected PySpice code.'}
        else:
            ev=self._evaluate_spice(source,self.manifest,self.case['targets'],folder)
            if ev.passed:return 'pass',source,None
            user=feedback_message(ev.as_dict())
        next_turn=messages+[{'role':'assistant','content':answer},user] if n<self.max_calls else None
        if next_turn:(folder/'next.json').write_text(json.dumps(next_turn,indent=2))
        return ev.failure_stage if ev else 'generation',source,next_turn


def replay(item):
    (m,t,r,a),f,j,end=item
    case=CASES[t];n=end['attempt'];src=f/f'attempt_{n}'
    out=OUT/'analog_replay'/m/t/str(r)
    adapter=Feedback(None,analogcoder_root=BASE/'external/analogcoder',temperature=.3,max_calls=3,ngspice='ngspice',timeout_seconds=90,
                     evaluator=lambda d,w,**kw:evaluate_candidate(d,case,w,**kw))
    first=adapter.start(case,False)
    prompt=read(src/'prompt.json');answer=(src/'response.txt').read_text()
    match=first==read(f/'attempt_1/prompt.json')
    stage,source,follow=adapter.advance(prompt,answer,n,out)
    expected='pass' if j['passed'] else end['evaluation']['failure_stage']
    same_prompt=follow==read(OUT/f'inputs/analog_feedback/{m}_{t}_{r}.json') if expected!='pass' and n<3 else follow is None
    cell=''
    if m=='v4' and t=='eda_005' and r==1:
        start=adapter.start(case,True)
        alt=answer.replace("circuit.R('IN', 'IN', 'INV', 1@u_kΩ)","resistor_pair(circuit, 'IN', 'F', 'IN', 'INV', 'OUT', 1@u_kΩ, 10@u_kΩ)").replace("circuit.R('F', 'OUT', 'INV', 10@u_kΩ)",'')
        assert 'resistor_pair(' in alt
        result,flat,more=adapter.advance(start,alt,1,out/'cell')
        assert flat.read_text()==source.read_text() and result==stage and more is None
        cell='pair_expanded_identical'
    return dict(model=m,task=t,repeat=r,attempt=n,original=expected,replay=stage,first_prompt=match,
                same_netlist=source.exists() and source.read_text()==deck(f,end),next_turn=follow is not None,feedback_or_stop_match=same_prompt,cell=cell)

if __name__=='__main__':
    from concurrent.futures import ProcessPoolExecutor
    eligible=[item for item in trials() if item[0][-1]=='analogcoder' and item[-1].get('evaluation')]
    with ProcessPoolExecutor(3) as pool:rows=list(pool.map(replay,eligible))
    write('analog_replay.csv',rows)
    print(len(rows),Counter((x['first_prompt'],x['same_netlist'],x['original']==x['replay'],x['feedback_or_stop_match'],x['next_turn']) for x in rows))
