"""Four development cases only. Offline by default. Separate per-stage metering and hard call limits."""
import argparse,math,json,os,random,re,sys
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
from archive import CASES, FINAL, ROOT, read
from revised_catalog import Catalog,bindings_for
from revised_policy import R1,normalize,evaluate_text
from pure_binding import Selection,FORMAL,_normalize_circuit_type
from budget_replay import EXPERTS,generate,netlist_engine,MODEL_CONTRACT
from analog_loop import Feedback,BASE,CELL

from generation_adapters import _extract_code,_run_pyspice_export
from comparison_inputs import feedback_message
from recoveries import rename

TASKS=('eda_005','eda_009','eda_007','eda_207')
ARMS=('full','pure','feedback','reuse')
LIMITS={'full':(0,3),'pure':(4,3),'feedback':(0,3),'reuse':(1,3)}
MAX_CALLS=sum(sum(v) for v in LIMITS.values())*len(TASKS)
REQUEST=RETURN='deepseek-ai/DeepSeek-V4-Flash'
PROVIDER='https://api.siliconflow.cn/v1'
CELLS={'resistor_pair':CELL,
       'rc_branch':'''def rc_branch(circuit, ref_r, ref_c, a, b, c, resistance, capacitance):
    if len({str(x).upper() for x in (a,b,c)}) != 3:
        raise ValueError('rc_branch requires three distinct ports')
    circuit.R(ref_r, a, b, resistance)
    circuit.C(ref_c, b, c, capacitance)
''',
       'parallel_rc':'''def parallel_rc(circuit, ref_r, ref_c, a, b, resistance, capacitance):
    if str(a).upper()==str(b).upper():
        raise ValueError('parallel_rc requires two distinct ports')
    circuit.R(ref_r, a, b, resistance)
    circuit.C(ref_c, a, b, capacitance)
'''}


def save(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x') as stream:json.dump(data,stream,indent=2,ensure_ascii=False)


def obj(text):
    if text.strip().startswith('```'):text=_extract_code(text,'(?:json)?')
    value=json.loads(text)
    if not isinstance(value,dict):raise ValueError('expected JSON object')
    return value


def redact(text):return re.sub(r'/(?:home|Users|tmp|private)/[^\s"\\]+','[artifact]',text)


class Meter:
    def __init__(self,root,live):
        self.root=root;self.live=live;self.log=[]
        netlist_engine.EXPLICIT_DISABLE_THINKING=True;netlist_engine.MODEL_NAME=REQUEST
        if live:
            raise RuntimeError("Use the explicit runner transport")

    def call(self,task,arm,phase,messages,seed,offline=''):
        n=sum(x['task']==task and x['arm']==arm and x['stage']==phase for x in self.log)
        if n>=LIMITS[arm][int(phase=='generation')] or len(self.log)>=MAX_CALLS:raise RuntimeError('budget stop')
        folder=self.root/task/arm/f'{phase}_{n+1}'
        request=dict(model=REQUEST,messages=messages,temperature=.3,seed=seed,extra_body={'enable_thinking':False})
        if re.search(r'/(home|Users)/',json.dumps(request)):raise RuntimeError('unexpected private path')
        save(folder/'request.json',request)
        record=dict(task=task,arm=arm,stage=phase,ordinal=n+1,tokens=0,live=self.live)
        self.log.append(record)
        if self.live:
            try:response=self.send(**request)
            except Exception as e:
                error=dict(error=type(e).__name__,status=getattr(e,'status_code',None));save(folder/'transport.json',error)
                raise RuntimeError('service stop '+str(error)) from None
            save(folder/'response.json',response.model_dump(mode='json'))
            u=response.usage
            if response.model!=RETURN or not u or any(type(v)!=int or v<=0 for v in (u.total_tokens,u.prompt_tokens,u.completion_tokens)) or u.total_tokens!=u.prompt_tokens+u.completion_tokens:
                raise RuntimeError('model or usage stop')
            record.update(tokens=response.usage.total_tokens,input=response.usage.prompt_tokens,output=response.usage.completion_tokens,model=response.model)
            if not response.choices or not response.choices[0].message.content:raise RuntimeError('empty response stop')
        else:
            if not offline:raise RuntimeError('offline response unavailable')
            response=SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=offline))])
        save(folder/'meter.json',record)
        return response


def select(meter,task,seed,catalog,folder):
    picker=Selection(CASES[task]['user_requirement'],catalog.search)
    picker.messages[0]['content']+=' You have up to four turns including final binding. Give each physical instance its own unique UID. Use the query and option interface only.'
    fallback=''
    if not meter.live:
        base=FINAL.parent/'component_studies/component_planning_50/raw_batches'
        path=next(base.glob(f'*/results/v4/{task}/no_elaboration/retrieved.json'))
        fallback=json.dumps(dict(queries=[x['query'] for x in read(path)]))
    for i in range(4):
        reply=meter.call(task,'pure','planning',picker.messages,seed+i,fallback).choices[0].message.content
        try:
            selection=obj(reply)
            if 'queries' in selection:
                if len(selection['queries'])>32:raise ValueError('query limit')
                result=picker.search(selection['queries'])
                if not meter.live:fallback=json.dumps(dict(components=[dict(uid='PART'+str(n),option=x['option'],lib_id=x['component']['lib_id']) for n,x in enumerate(result,1) if x['component']]))
                continue
            parts=selection['components']
            if not isinstance(parts,list) or len(parts)>32 or not all(isinstance(c,dict) for c in parts):raise ValueError('invalid components')
            plan,data,_=picker.bind(parts)
            if len(plan['components'])>64:raise ValueError('too many components')
            return plan,data
        except (ValueError,KeyError,TypeError) as exc:
            picker.messages.extend([dict(role='assistant',content=reply),dict(role='user',content='Invalid selection: '+str(exc)[:180]+'. Retry with valid JSON and returned options.')])
    return None,None


def score(text,case,folder):
    revised,renamed,reason=normalize(text,case)
    save(folder/'normalization.json',dict(raw=text,normalized=revised,renamed=renamed,unresolved=reason))
    try:return evaluate_text(revised,case,folder/'evaluation')
    except ValueError as exc:
        if not str(exc).startswith('unsupported directive '):raise
        failure=dict(passed=False,failure_stage='parse',detail=redact(str(exc)))
        save(folder/'rejection.json',failure)
        return SimpleNamespace(**failure,as_dict=lambda:failure)


def public_target(case):
    metric=case['targets']['metric'];value=case['targets']['value']
    if metric=='gain_real_v_per_v':
        metric='max_gain_db' if 'common-emitter' in case['user_requirement'].lower() else 'midband_gain_db'
        value=20*math.log10(abs(value))
    elif metric=='dc_voltage_v':metric='v_out_avg_v'
    elif metric=='load_current_a':metric='led_current_ma';value*=1000
    elif metric!='cutoff_freq_hz':raise ValueError('unsupported public target')
    return dict(metric=metric,value=value)
