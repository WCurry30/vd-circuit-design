"""Four development cases only. Offline by default. Separate per-stage metering and hard call limits."""
import argparse,math,json,os,random,re,sys
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
import os
from archive import CASES,FINAL,ROOT,read
from revised_catalog import Catalog,bindings_for
from revised_policy import R1,normalize,evaluate_text
from pure_binding import Selection,FORMAL,_normalize_circuit_type
from budget_replay import EXPERTS,generate,netlist_engine,MODEL_CONTRACT
from analog_loop import Feedback,BASE,CELL
from alignment_config import provider_blocks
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
            providers=provider_blocks(Path(os.environ.get('EDA_ENV_FILE', ROOT / '.env')))
            p=providers.get(REQUEST) or providers['deepseek-ai/DeepSeek-V4.1-Flash']
            if p['URL'].rstrip('/')!=PROVIDER:raise RuntimeError('SiliconFlow endpoint mismatch')
            os.environ['EDA_API_MAX_RETRIES']='0'
            netlist_engine.API_KEY=p['KEY'];netlist_engine.BASE_URL=p['URL']
            self.send=netlist_engine.NetlistEngine().client.chat.completions.create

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


def synth(meter,task,arm,seed,unit,folder,catalog):
    case=CASES[task];target=public_target(case)
    if arm=='full':
        prep=read(unit/'preparation.json')
        assert target==prep['plan']['_benchmark_targets']
        plan=deepcopy(prep['plan']);data=prep['retrieved']
        for c in plan['components']:
            uid=c['uid'];old=data.get(uid);part=catalog.search(c['search_query'])['data']
            if (part or {}).get('lib_id')!=(catalog.resolve(c['search_query'],old)[0] or {}).get('lib_id'):
                raise RuntimeError('Full archived and live lookup disagree')
            data[uid]=dict(part,uid=uid,planned_value=(old or {}).get('planned_value','')) if part else None
    else:
        plan,data=select(meter,task,seed,catalog,folder)
        if not plan:return [],'binding_failed'
        plan.update(elaborated_requirement=case['user_requirement'],circuit_type=_normalize_circuit_type(case['user_requirement'],'amplifier'))
    plan['elaborated_requirement']+='\nShared public interface:\n'+case['interface']+'\nPublic topology acceptance scope:\n'+FORMAL['public_topology_scope'][case['topology']]
    plan['model_contract']=MODEL_CONTRACT
    save(folder/'retrieved.json',data);save(folder/'plan.json',plan)
    expert=EXPERTS[plan['circuit_type']]();expert.set_targets(target)
    engine=netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
    history=[]
    def call(**request):
        raw='' if meter.live else read(unit/'full/calls/call_01/response.json')['choices'][0]['message']['content']
        return meter.call(task,arm,'generation',request['messages'],request['seed'],raw)
    engine.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=call)))
    for n in range(1,4):
        try:text=generate(engine,expert,plan,folder,'full',seed,history)
        except (ValueError,TypeError,AttributeError) as exc:
            if not engine.last_response:raise
            history.append(dict(attempt=n,deck=None,feedback='Invalid SPICE: '+redact(str(exc))[:240],passed=False));continue
        if engine.last_component_bindings!=bindings_for(plan['components'],data):raise RuntimeError('binding mismatch')
        ev=score(text,case,folder/f'attempt_{n}')
        history.append(dict(attempt=n,deck=text,feedback=redact(ev.detail or ''),passed=ev.passed))
        if ev.passed:break
    return history,''


def analog(meter,task,arm,seed,unit,folder):
    case=CASES[task];adapter=Feedback(None,analogcoder_root=BASE/'external/analogcoder',temperature=.3,max_calls=3,ngspice='ngspice',timeout_seconds=90)
    messages=adapter.start(case,False);selected=[];helpers='';history=[]
    if arm=='reuse':
        selector=[dict(role='system',content='Select useful parameterized PySpice cells. Return JSON {"cells":["name"]}. Use an empty list when none fits.\n'+'\n'.join(CELLS.values())),dict(role='user',content=case['user_requirement'])]
        reply=meter.call(task,arm,'planning',selector,seed,json.dumps(dict(cells=list(CELLS)))).choices[0].message.content
        try:
            selected=obj(reply)['cells']
            if not isinstance(selected,list) or len(set(selected))!=len(selected) or not all(k in CELLS for k in selected):raise ValueError('bad cell selection')
        except (KeyError,ValueError,TypeError):return [],'cell_selection_failed'
        helpers='\n'.join(CELLS[k] for k in selected)
        if helpers:
            messages[1]['content']=messages[1]['content'].replace('6. Avoid using subcircuits.','6. The following functions are available in the sandbox. Call them by name without redefinition. Do not emit local .subckt or .model definitions.\n'+helpers)
            assert helpers in messages[1]['content']
        save(folder/'selection.json',selected)
    for n in range(1,4):
        work=folder/f'attempt_{n}';work.mkdir(parents=True)
        old='' if meter.live else (unit/'analogcoder/attempt_1/response.txt').read_text()
        answer=meter.call(task,arm,'generation',messages,seed+n-1,old).choices[0].message.content
        text=None;used=[];passed=False
        try:
            code=_extract_code(answer,'(?:python|pyspice)')
            used=[k for k in selected if re.search(r'\b'+k+r'\s*\(',code)]
            source,error=_run_pyspice_export(helpers+'\n'+code,work/'sandbox',timeout_seconds=90)
            if error:
                if 'bwrap:' in error or 'sandbox execution failed' in error:raise RuntimeError('sandbox unavailable')
                raise ValueError(error)
        except ValueError as exc:
            feedback='Python execution failed. Return complete corrected PySpice code. '+redact(str(exc))[:1000]
        else:
            text=source.read_text();ev=score(text,case,work);passed=ev.passed
            feedback='' if passed else feedback_message(ev.as_dict())['content']
        history.append(dict(attempt=n,deck=text,feedback=feedback,passed=passed,helper_mentions=used))
        if passed:break
        messages.extend([dict(role='assistant',content=answer),dict(role='user',content=feedback)])
    return history,''


def main(live):
    os.umask(0o077);root=R1/('pilot_live' if live else 'pilot_offline');root.mkdir()
    save(root/'protocol.json',dict(tasks=TASKS,limits=LIMITS,call_limit=MAX_CALLS,mode='live' if live else 'archive_replay_only',provider=PROVIDER,requested=REQUEST,response=RETURN,enable_thinking=False,library=CELLS,order_seed=24031,approval_for_scale=False,full_preparation='archived v4 repeat 1, revised bindings',stop='first joint pass; stop on transport or metering anomaly',review='pause if either strong baseline is within one success of Full or ahead; never auto-scale'))
    meter=Meter(root,live);catalog=Catalog();netlist_engine.component_bindings=bindings_for
    rng=random.Random(24031);results=[]
    try:
        execute(root,live,meter,catalog,rng,results)
    finally:
        save(root/'records.json',results);save(root/'meter.json',meter.log)


def execute(root,live,meter,catalog,rng,results):
    for task in TASKS:
        unit=FINAL/f'records/units/v4/{task}/1';seed=read(unit/'full/calls/call_01/request.json')['seed'];order=list(ARMS);rng.shuffle(order)
        for arm in order:
            folder=root/task/arm
            if arm in ('full','pure'):history,error=synth(meter,task,arm,seed,unit,folder,catalog)
            else:history,error=analog(meter,task,arm,seed,unit,folder)
            save(folder/'history.json',history)
            billed=[x for x in meter.log if x['task']==task and x['arm']==arm]
            cached=read(unit/'preparation.json')['usage'] if arm=='full' else []
            success=bool(history and history[-1]['passed']);decks=[v['deck'] for v in history]
            row=dict(task=task,arm=arm,live=live,passed=success,error=error,planning=sum(v['stage']=='planning' for v in billed),generation=sum(v['stage']=='generation' for v in billed),calls=len(billed),planning_tokens=sum(v['tokens'] for v in billed if v['stage']=='planning'),generation_tokens=sum(v['tokens'] for v in billed if v['stage']=='generation'),cached_calls=len(cached),cached_tokens=sum(v['total_tokens'] for v in cached),first_rename=success and len(decks)>1 and rename(decks[0],decks[-1]),last_rename=success and len(decks)>1 and rename(decks[-2],decks[-1]))
            save(folder/'result.json',row);results.append(row);print(task,arm,'recorded',len(meter.log),flush=True)
    if live:
        wins={a:sum(x['passed'] for x in results if x['arm']==a) for a in ARMS}
        save(root/'decision.json',dict(wins=wins,pause_for_performance=max(wins['pure'],wins['reuse'])>=wins['full']-1,full_run_authorized=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--approved-68',action='store_true');main(p.parse_args().approved_68)
