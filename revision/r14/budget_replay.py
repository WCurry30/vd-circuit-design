"""Offline validation of a prospective equal-cap generation policy. Never issue API calls."""
from archive import ROOT, FINAL, CASES, read, write
from types import SimpleNamespace
from copy import deepcopy
import sys
sys.path.insert(0,str(ROOT/'revision/r14/development'))
import netlist_engine
from repair_history import repair_feedback
from unified_benchmark import MODEL_CONTRACT
from runtime_experts.filter_expert import FilterExpert
from runtime_experts.opamp_amplifier_expert import OpAmpAmplifierExpert
from runtime_experts.bjt_amplifier_expert import BjtAmplifierExpert
from runtime_experts.led_constant_current_expert import LedConstantCurrentExpert
from runtime_experts.zener_regulator_expert import ZenerRegulatorExpert

EXPERTS=dict(filter=FilterExpert,opamp_amplifier=OpAmpAmplifierExpert,bjt_amplifier=BjtAmplifierExpert,
             zener_regulator=ZenerRegulatorExpert,led_constant_current=LedConstantCurrentExpert)
CAP=3


def generate(engine,expert,plan,folder,arm,seed,history):
    if arm not in ('full','equal_call'):raise ValueError(arm)
    if len(history)>=CAP or any(h['passed'] for h in history):raise StopIteration
    repair=arm=='full' and bool(history)
    n=len(history)+1
    return engine.generate_spice(deepcopy(plan),expert,iteration=n if repair else 1,
        previous_spice=history[-1]['deck'] if repair else None,
        feedback=repair_feedback(history) if repair else None,
        retrieved_path=str(folder/'retrieved.json'),temperature=.3,seed=seed+n-1)


class RequestCaptured(Exception):pass


class ArchiveClient:
    def __init__(self):self.chat=SimpleNamespace(completions=self)
    def create(self,**kwargs):
        self.request=kwargs
        if self.response is None:raise RequestCaptured
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.response))])


def main():
    manifest=read(ROOT/'experiments/formal_manifest.json')
    netlist_engine.MODEL_NAME='deepseek-v4-flash'
    netlist_engine.EXPLICIT_DISABLE_THINKING=True
    rows=[]
    for t,c in CASES.items():
        for r in range(1,4):
            unit=FINAL/'records/units/v4'/t/str(r)
            first=read(unit/'full/calls/call_01/request.json')
            prep=read(unit/'preparation.json')
            plan=prep['plan']
            plan['elaborated_requirement']+='\nShared public interface:\n'+c['interface']+'\nPublic topology acceptance scope:\n'+manifest['public_topology_scope'][c['topology']]
            plan['model_contract']=MODEL_CONTRACT
            seed=manifest['seed_base']+int(t[-3:])*10+r
            for arm in ('full','equal_call'):
                folder=unit/arm
                j=read(folder/'record.json')
                expert=EXPERTS[plan['circuit_type']](); expert.set_targets(plan['_benchmark_targets'])
                engine=netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
                engine.client=ArchiveClient()
                history=[]
                # Construct all three independent prompts, even for archived early stops.
                for n in range(1,CAP+1):
                    replay=arm=='full' and n<=len(j['attempts'])
                    target=folder/f'calls/call_{n:02}'
                    engine.client.response=read(target/'response.json')['choices'][0]['message']['content'] if replay else None
                    try: code=generate(engine,expert,plan,folder,arm,seed,history)
                    except StopIteration:break
                    except RequestCaptured:code=None
                    except (ValueError,TypeError,AttributeError):
                        if not replay or j['attempts'][n-1]['deck']:raise
                        code=None
                    expected=read(target/'request.json') if replay else dict(first,seed=seed+n-1)
                    got=engine.client.request
                    if expected!=got:
                        import difflib
                        print(t,r,arm,n,[k for k in expected if got.get(k)!=expected[k]])
                        for x,y in zip(expected['messages'],got['messages']):
                            print('\n'.join(difflib.unified_diff(x['content'].splitlines(),y['content'].splitlines(),n=0))[:400])
                        raise ValueError('prompt mismatch')
                    rows.append(dict(task=t,repeat=r,arm=arm,attempt=n,seed=got['seed'],mode='archived' if replay else 'request_only',matched=True))
                    if replay:
                        att=j['attempts'][n-1]; ev=att['evaluation']
                        assert code==((folder/att['deck']).read_text() if att['deck'] else None),(t,r,n)
                        feedback=ev['detail'] if ev else 'Previous generation did not return a usable deck: '+att['detail']
                        history.append(dict(attempt=n,deck=code or engine.last_response,feedback=feedback,passed=bool(ev and ev['passed'])))
                    else:history.append(dict(attempt=n,deck=None,feedback=None,passed=False))
                assert len(history)==(j['generation_calls'] if arm=='full' else CAP)
                if arm=='equal_call' and j['selected_attempt']:
                    short=history[:j['selected_attempt']];short[-1]['passed']=True
                    try:generate(engine,expert,plan,folder,arm,seed,short)
                    except StopIteration:pass
                    else:raise ValueError('early stop failed')
    write('request_validation.csv',rows)
    print('Full archived calls',sum(x['arm']=='full' for x in rows),'independent templates',sum(x['arm']=='equal_call' for x in rows))

if __name__=='__main__':main()
