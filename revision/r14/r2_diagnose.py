"""Post-hoc mechanism probes only. No returns to paired scores or original budgets."""
import sys,re,json,ast
from types import SimpleNamespace
from r2_common import R2,save,read,Ledger,CASES,score2,table
from r2_paired import (netlist_engine,bindings_for,EXPERTS,public_target,generate,export_code,
                       CELLS,_extract_code,parse)

P=R2/'paired'


def ce(root):
    task='eda_007';src=P/task/'full';case=CASES[task];hist=read(src/'history.json');plan=read(src/'plan.json')
    seed=read(P/'protocol.json')['seeds'][task];netlist_engine.component_bindings=bindings_for
    assert len({x['deck'] for x in hist})==1
    old=read(src/'generation_2/request.json');results=[]
    save(root/'protocol.json',dict(task=task,cap=4,design='same first deck, seed, bindings and gate. Repeat second request with/without planner summary crossed with original/actionable feedback. One response each. Diagnostic only.'))
    for description,action in [(True,False),(False,True),(False,False),(True,True)]:
        work=root/f'summary_{int(description)}_action_{int(action)}';work.mkdir();meter=Ledger(work,[task],['full'],True)
        engine=netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
        def call(**kw):
            assert kw['messages']==old['messages'] and kw['seed']==old['seed']
            msg=kw['messages'][-1];text=msg['content']
            if not description:
                left,tail=text.split('\n\nPlanner elaboration:\n');_,right=tail.split('\nShared public interface:',1);text=left+'\nShared public interface:'+right
            if action:
                text+='\nRepair the failed circuit. The source called VCC currently feeds node 1, but the public supply net is VCC. Use the required net consistently. Check loaded gain against the target using the actual collector load in parallel with the collector resistor. Recompute the bias divider and emitter network with headroom before returning the revised deck. Do not repeat the failed deck.'
            msg['content']=text
            return meter.call(task,'full','generation',kw['messages'],kw['seed'])
        engine.client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=call)))
        expert=EXPERTS[plan['circuit_type']]();expert.set_targets(public_target(case))
        text=generate(engine,expert,plan,src,'full',seed,hist[:1]);ev=score2(text,case,work/'trial')
        save(work/'meter.json',meter.log);report=work/'trial/evaluation/joint_evaluation.json'
        results.append(dict(summary=description,actionable=action,same_deck=text==hist[0]['deck'],passed=ev['passed'],measured=ev['measured'],structure=all(read(report)['structure'].values()) if report.exists() else None,path=work.name))
    table(R2/'ce_probe.csv',results);print(results)


def cells(root):
    tasks=[t for t in read(P/'protocol.json')['orders'] if read(P/t/'reuse/selection.json')]
    save(root/'protocol.json',dict(tasks=tasks,cap=len(tasks),selection='reuse original selections, one optional instance declaration plus remaining PySpice code per selected case; diagnostics only'))
    meter=Ledger(root,tasks,['reuse'],True);records=[]
    for t in tasks:
        source=P/t/'reuse';req=read(source/'generation_1/request.json');selected=read(source/'selection.json')
        messages=req['messages'];messages[0]['content']+=' Return ONLY a JSON object containing instances and python. Do not use Markdown.'
        messages[1]['content']+='''\nFor this interface, return one JSON object. First choose optional cell instances using {"instances":[{"name":"a selected function","args":[...]}],"python":"..."}. Each args array contains the positional arguments AFTER circuit, using plain node and reference strings and numeric values in SI units (ground is "0"). Use [] when no cell fits. The python field is the complete PySpice code for the remaining elements and circuit initialization only, without fences. The sandbox appends calls for declared instances. Avoid duplicating these elements.'''
        work=root/t/'reuse';ev={};events=[];error='';instances=[];same=None
        raw=meter.call(t,'reuse','generation',messages,req['seed'],response_format={'type':'json_object'}).choices[0].message.content
        try:
            obj=parse(raw);code=obj['python'];instances=obj['instances'];assert isinstance(instances,list) and len(instances)<=12
            calls=[];flat=[]
            for item in instances:
                k=item['name'];args=item['args'];assert k in selected and isinstance(args,list) and len(args)==(6 if k=='parallel_rc' else 7)
                assert all(isinstance(v,str) and re.fullmatch(r'[\w.+-]+',v) for v in args[:-2]) and all(type(v) in (float,int) and v>0 for v in args[-2:])
                calls.append(k+'(circuit,'+','.join(map(repr,args))+')')
                r1,r2,a,b=args[:4];c=args[4] if k!='parallel_rc' else a
                flat.append(f'circuit.R({r1!r},{a!r},{b!r},{args[-2]!r})')
                if k=='resistor_pair':flat.append(f'circuit.R({r2!r},{c!r},{b!r},{args[-1]!r})')
                elif k=='rc_branch':flat.append(f'circuit.C({r2!r},{b!r},{c!r},{args[-1]!r})')
                else:flat.append(f'circuit.C({r2!r},{a!r},{b!r},{args[-1]!r})')
            net,events=export_code(code+'\n'+'\n'.join(calls),selected,work/'cells');ev=score2(net,CASES[t],work/'trial')
            if instances:
                direct,_=export_code(code+'\n'+'\n'.join(flat),[],work/'flat');same=direct==net
        except (KeyError,TypeError,AssertionError,ValueError) as exc:error=type(exc).__name__+' '+str(exc)[:160]
        records.append(dict(task=t,selected=' '.join(selected),declared=len(instances) if isinstance(instances,list) else None,events=json.dumps(events),equivalent=same,passed=ev.get('passed',False),measured=ev.get('measured'),error=error))
    table(R2/'cell_probe.csv',records);save(root/'meter.json',meter.log);print(records)

if __name__=='__main__' and sys.argv[1:]==['--live']:
    for method in [ce,cells]:
        root=R2/('probe_'+method.__name__);root.mkdir();method(root)
