"""Eliminate redundant role prediction. Keep generated UID, pin order and values intact."""
import sys,json,math,re
from collections import Counter
from r2_board_final import BoardCatalog,plan_full,read,R2,REQUEST,BOARD,FINAL,Ledger,parse,save,validate,measure,export,draw,table,_spice_number


def binding(parts):
    families={'Conn_01x02':'J','C':'C','R':'R','GND':'G'};count=Counter();refs={}
    for uid,part in parts.items():
        if not part or part['lib_id'] not in families:raise ValueError('unavailable or unexpected part')
        kind=families[part['lib_id']];count[kind]+=1;refs[uid]=kind+str(count[kind]) if kind!='G' else kind
    if count!=Counter(J=2,C=1,R=1,G=1):raise ValueError('physical inventory mismatch')
    if {'J1','J2'}<=set(refs) and {refs['J1'],refs['J2']}=={'J1','J2'}:refs.update(J1='J1',J2='J2')
    return refs


def convert(obj,parts,refs):
    if set(obj)!=set(parts):raise ValueError('return all supplied UIDs exactly once')
    maps=dict(uid={ref:uid for uid,ref in refs.items()},nets={ref:obj[uid]['pins'] for uid,ref in refs.items()},values={ref:obj[uid]['value'] for uid,ref in refs.items() if ref in ('R1','C1')})
    return maps,validate(maps,parts)


def deliver(path,parsed,folder):
    mapping,(symbols,values,nets)=parsed
    pins={f'{ref}:{j}':('0' if net=='GND' else net) for ref,ls in nets.items() if ref!='G' for j,net in enumerate(ls,1)}
    before,u=measure(folder,'generated',values,pins);sch=folder/'design.kicad_sch';draw(sch,symbols,values,nets)
    exported,actual=export(sch);assert actual==pins and len(actual)==8
    assert {k:v[0] for k,v in exported.items()}=={k:v['lib_id'] for k,v in symbols.items() if k!='#PWR01'}
    vals={ref:exported[ref][1] for ref in values};assert vals==values
    after,v=measure(folder,'from_xml',vals,actual);assert len(u)==len(v) and all(x[0]==y[0] for x,y in zip(u,v))
    delta=max(abs(x[1]-y[1]) for x,y in zip(u,v));assert delta<1e-6
    save(folder/'pins.json',dict(source=str(path.relative_to(R2)),mapping=mapping,from_xml=actual))
    return dict(source=str(path.relative_to(R2)),passed=900<=before<=1100 and 900<=after<=1100,R=vals['R1'],C=vals['C1'],before=before,xml=after,analytic=1/(2*math.pi*_spice_number(vals['R1'])*_spice_number(vals['C1'])),samples=len(v),max_delta_db=delta,matched_pins=len(actual))


def run():
    task=next(x for x in read(FINAL.parent/'component_studies/component_planning_50/statistics/tasks.json') if x['id']==BOARD)
    req=task['user_requirement'];seed=task['seed'];root=R2/'board_bound';root.mkdir();folder=root/BOARD/'full'
    save(root/'protocol.json',dict(requirement=req,model=REQUEST,seed=seed,cap=7,planning_source='fresh',roles='computed before model from indexed physical catalog',tolerance_hz=[900,1100],sweep='200/dec 1..10^7 Hz',max_curve_delta_dB=1e-6,fixture='J1.1 input, J2.1 output, pin 2 ground',reference_wiring=False))
    meter=Ledger(root,[BOARD],['full'],True)
    try:
        plan,parts=plan_full(meter,BOARD,req,seed,folder,BoardCatalog());save(folder/'plan.json',plan);save(folder/'retrieved.json',parts)
        refs=binding(parts);save(folder/'bindings.json',refs)
        brief={k:dict(ref=refs[k],lib_id=v['lib_id'],pins=[p['num'] for p in v['pins']],suggested=v.get('planned_value')) for k,v in parts.items()}
        messages=[dict(role='system',content='Generate the netlist as a single JSON object keyed by exact physical UID. For each UID return pins (array of net names in ascending pin number order, using IN, OUT, GND) and value (SPICE string for passive parts, e.g. 2k, 5n, without unit letters, otherwise empty). The public test fixture uses J1 as input and J2 as output, signal on pin 1, ground on pin 2. No prose.'),dict(role='user',content=plan['elaborated_requirement']+'\nPhysical UID to reference and symbol table:\n'+json.dumps(brief)+'\nUse ONLY these top-level JSON keys: '+json.dumps(list(brief)))]
        for i in range(1,4):
            work=folder/f'attempt_{i}';work.mkdir()
            answer=meter.call(BOARD,'full','generation',messages,seed+i-1,response_format={'type':'json_object'}).choices[0].message.content
            try:parsed=convert(parse(answer),parts,refs)
            except (KeyError,ValueError,TypeError) as exc:reason=str(exc)[:180]
            else:
                row=deliver(folder/f'generation_{i}',parsed,work)
                if row['passed']:
                    table(R2/'board_bound.csv',[row]);print(row);return
                reason=f"cutoff {row['before']} Hz outside 900 to 1100 Hz"
            save(work/'error.json',dict(reason=reason));messages.extend([dict(role='assistant',content=answer),dict(role='user',content='Return corrected JSON. '+reason)])
        print('board failed')
    finally:save(root/'meter.json',meter.log)


def replay():
    records=[];root=R2/'board_bound_replay';root.mkdir()
    for name in ('board_uid','board_final'):
        base=R2/name/BOARD/'full';parts=read(base/'retrieved.json');refs=binding(parts)
        for f in sorted(base.glob('generation_*')):
            work=root/name/f.name;work.mkdir(parents=True);obj=parse(read(f/'response.json')['choices'][0]['message']['content'])
            records.append(deliver(f,convert(obj,parts,refs),work))
    table(R2/'board_bound_replay.csv',records);print(len(records),sum(r['passed'] for r in records))

if __name__=='__main__':
    if sys.argv[1:]==['--live']:run()
    else:replay()
