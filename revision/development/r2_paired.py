"""Four paired development tasks, fresh preparation and metered synthesis, no automatic scaling."""
import sys,random,ast
from r2_common import (R2,REQUEST,save,read,CASES,Ledger,LIMITS,TASKS,SharedCatalog,plan_full,
                       score2,redact,parse,SimpleNamespace,json,re,statements)
from pilot_revised import (CELLS,FORMAL,BASE,Feedback,public_target,netlist_engine,EXPERTS,
    generate,bindings_for,_normalize_circuit_type,_extract_code,_run_pyspice_export,
    rename,feedback_message,Selection,MODEL_CONTRACT)


def select(meter,task,seed,catalog):
    picker=Selection(CASES[task]['user_requirement'],catalog.search)
    picker.messages[0]['content']+=' You have four turns including binding. Use distinct UIDs. Bind as soon as sufficient options are available.'
    for i in range(4):
        answer=meter.call(task,'pure','planning',picker.messages,seed+i,response_format={'type':'json_object'}).choices[0].message.content
        try:
            obj=parse(answer)
            if 'queries' in obj:
                if len(obj['queries'])>32:raise ValueError('query limit')
                picker.search(obj['queries']);continue
            items=obj['components']
            if not isinstance(items,list) or len(items)>32 or not all(isinstance(c,dict) for c in items):raise ValueError('invalid components')
            plan,data,_=picker.bind(items)
            if len(plan['components'])>64:raise ValueError('too many components')
            return plan,data
        except (ValueError,KeyError,TypeError) as e:
            picker.messages.extend([dict(role='assistant',content=answer),dict(role='user',content='Retry with valid options: '+str(e)[:180])])
    return None,None


def synth(meter,task,arm,seed,folder,catalog):
    case=CASES[task];req=case['user_requirement']
    if arm=='full':plan,data=plan_full(meter,task,req,seed,folder,catalog)
    else:
        plan,data=select(meter,task,seed,catalog)
        if plan:plan['elaborated_requirement']=req
    if not plan:return [],'binding_failed'
    route=_normalize_circuit_type(req,'amplifier');plan['circuit_type']=route
    plan['elaborated_requirement']+='\nShared public interface:\n'+case['interface']+'\nPublic topology acceptance scope:\n'+FORMAL['public_topology_scope'][case['topology']]
    plan['model_contract']=MODEL_CONTRACT+'\nStart with a device or * comment. Every title must start with *.'
    save(folder/'retrieved.json',data);save(folder/'plan.json',plan)
    expert=EXPERTS[route]();expert.set_targets(public_target(case))
    engine=netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
    def call(**req):return meter.call(task,arm,'generation',req['messages'],req['seed'])
    engine.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=call)))
    history=[]
    for n in range(1,4):
        try:text=generate(engine,expert,plan,folder,'full',seed,history)
        except (ValueError,TypeError,AttributeError) as exc:
            if not engine.last_response:raise
            history.append(dict(attempt=n,deck=None,feedback='Invalid SPICE: '+redact(str(exc))[:240],passed=False));continue
        if engine.last_component_bindings!=bindings_for(plan['components'],data):raise RuntimeError('binding mismatch')
        ev=score2(text,case,folder/f'attempt_{n}')
        history.append(dict(attempt=n,deck=text,feedback=redact(ev['detail'] or ''),passed=ev['passed']))
        if ev['passed']:break
    return history,''


def instrument(name):
    args=CELLS[name].split('(',1)[1].split(')',1)[0].split(', ')
    return CELLS[name]+f"    print('__CELL_RETURN__', '{name}', {args[1]}, {args[2]})\n"


def export_code(code,selected,work):
    try:tree=ast.parse(code)
    except SyntaxError:tree=None
    if tree and any(isinstance(n,ast.FunctionDef) and n.name in selected for n in ast.walk(tree)):
        raise ValueError('Do not redefine supplied helpers. Use their declared signatures directly.')
    helpers='\n'.join(instrument(k) for k in selected)
    source,error=_run_pyspice_export(helpers+'\n'+code,work/'sandbox',timeout_seconds=90)
    if error:
        if 'bwrap:' in error or 'sandbox execution failed' in error:raise RuntimeError('sandbox unavailable')
        raise ValueError(error)
    text=source.read_text();events=[]
    for line in (work/'sandbox/generated.stdout').read_text().splitlines():
        if not line.startswith('__CELL_RETURN__ '):continue
        parts=line.split()
        if len(parts)!=4 or parts[1] not in selected:continue
        _,cell,r1,r2=parts;names=['R'+r1,('R' if cell=='resistor_pair' else 'C')+r2]
        devices=[v.split()[0] for v in text.splitlines() if v.strip()]
        events.append(dict(cell=cell,refs=names,expanded=all(devices.count(k)==1 for k in names)))
    return text,events
