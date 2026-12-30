"""Live board demonstration. Require the model to return every connection including connectors."""
import sys,math,uuid
from r2_common import *
from archive import FINAL
from highpass_control import measure,export
from shared_spice_evaluator import _spice_number


def draw(sch,parts,vals,labels):
    libs={};body=[];sheet=uuid.uuid4()
    for i,(ref,data) in enumerate(parts.items()):
        name=data['lib_id'];value=vals.get(ref,name);x=40.64+50.8*i;y=63.5
        if ref=='#PWR01':x,y=40.64-5.08,66.04
        libs[name]=data['raw_symbol_definition'].replace(f'(symbol "{name}"',f'(symbol "Project_Lib:{name}"',1)
        body.append(f'''(symbol (lib_id "Project_Lib:{name}") (at {x:.3f} {y} 0) (unit 1) (uuid {uuid.uuid4()})
          (property "Reference" "{ref}" (at {x:.3f} {y-10.16:.3f} 0) (effects (font (size 1.27 1.27))))
          (property "Value" "{value}" (at {x:.3f} {y+10.16:.3f} 0) (effects (font (size 1.27 1.27))))
          (instances (project "design" (path "/{sheet}" (reference "{ref}") (unit 1)))) )''')
        if ref=='#PWR01':continue
        for pin in data['pins']:
            no=int(pin['num']);label=labels[ref][no-1]
            if ref=='J1' and no==2:
                assert abs(x+pin['x']-35.56)<1e-6 and abs(y-pin['y']-66.04)<1e-6
                continue
            body.append(f'''(global_label "{label}" (shape bidirectional) (at {x+pin['x']:.4f} {y-pin['y']:.4f} 180)
                (effects (font (size 1.27 1.27)) (justify right)) (uuid {uuid.uuid4()}))''')
    sch.write_text(f'(kicad_sch (version 20231120) (generator "r2") (uuid {sheet}) (paper "A4") (lib_symbols\n'+'\n'.join(libs.values())+')\n'+'\n'.join(body)+'\n(sheet_instances (path "/" (page "1"))))\n')


def validate(obj,parts):
    uid=obj['uid'];nets=obj['nets'];values=obj['values']
    required={'J1':'Conn_01x02','J2':'Conn_01x02','C1':'C','R1':'R','G':'GND'}
    if set(uid)!=set(required) or len(set(uid.values()))!=5 or set(uid.values())!=set(parts):raise ValueError('each of five required physical symbols must map to one UID')
    for ref,lib in required.items():
        part=parts[uid[ref]]
        if not part or part['lib_id']!=lib:raise ValueError('library mismatch '+ref)
        if {str(x['num']) for x in part['pins']}!=({'1'} if ref=='G' else {'1','2'}):raise ValueError('physical port mismatch')
    if set(nets)!=set(required) or nets['G']!=['GND'] or nets['J1']!=['IN','GND'] or nets['J2']!=['OUT','GND']:raise ValueError('connector or GND pin assignment does not match public interface')
    if sorted(nets['C1'])!=['IN','OUT'] or sorted(nets['R1'])!=['GND','OUT']:raise ValueError('series/shunt topology fails requirement')
    if set(values)!={'C1','R1'} or not all(re.fullmatch(r'(?i)(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+|meg|[kmunp])?',v) for v in values.values()):raise ValueError('positive SPICE numeric values only, no trailing units')
    if not all(0<_spice_number(v)<1e15 for v in values.values()):raise ValueError('invalid values')
    return {k:parts[uid[k]] for k in ('J1','C1','R1','J2')}|{'#PWR01':parts[uid['G']]},values,nets


def run():
    task=next(x for x in read(FINAL.parent/'component_studies/component_planning_50/statistics/tasks.json') if x['id']==BOARD)
    req=task['user_requirement'];seed=task['seed'];root=R2/'board';root.mkdir();folder=root/BOARD/'full'
    save(root/'protocol.json',dict(requirement=req,model=REQUEST,seed=seed,cap=7,tolerance_hz=[900,1100],sweep='200/dec 1..10^7 Hz',max_curve_delta_dB=1e-6,fixture='J1.1 input, J2.1 output, pin 2 ground',reference_wiring=False))
    meter=Ledger(root,[BOARD],['full'],True)
    try:
        plan,parts=plan_full(meter,BOARD,req,seed,folder,SharedCatalog());save(folder/'plan.json',plan);save(folder/'retrieved.json',parts)
        if not plan:raise RuntimeError('no valid plan')
        brief={k:dict(lib_id=v['lib_id'],pins=[p['num'] for p in v['pins']],suggested=v.get('planned_value')) if v else None for k,v in parts.items()}
        print(brief,flush=True)
        messages=[dict(role='system',content='Synthesize the circuit as one JSON object. Return uid mapping each of J1 (input), J2 (output), R1, C1, G (ground) to a distinct supplied physical UID. Return nets mapping each reference to a list of net names in physical pin number order. Use IN, OUT, GND. The public test fixture uses connector pin 1 for signal and pin 2 for ground. Return values mapping R1 and C1 to positive SPICE strings, e.g. 2k, 5n, without unit letters. No other components or prose. Keys: uid, nets, values.'),dict(role='user',content=plan['elaborated_requirement']+'\nBound symbols:\n'+json.dumps(brief))]
        for i in range(1,4):
            work=folder/f'attempt_{i}';work.mkdir()
            answer=meter.call(BOARD,'full','generation',messages,seed+i-1,response_format={'type':'json_object'}).choices[0].message.content
            try:
                wiring=parse(answer);symbols,values,nets=validate(wiring,parts)
                pins={f'{ref}:{j}':('0' if net=='GND' else net) for ref,ls in nets.items() if ref!='G' for j,net in enumerate(ls,1)}
                before,u=measure(work,'generated',values,pins)
                if not 900<=before<=1100:raise ValueError(f'cutoff {before} Hz outside 900 to 1100 Hz')
            except (ValueError,KeyError,TypeError) as e:
                why=redact(str(e))[:240];save(work/'error.json',dict(error=why));messages.extend([dict(role='assistant',content=answer),dict(role='user',content='Correct this error and return a complete JSON object: '+why)]);continue
            sch=work/'design.kicad_sch';draw(sch,symbols,values,nets);exported,actual=export(sch)
            if pins!=actual or {k:v[0] for k,v in exported.items()}!={k:v['lib_id'] for k,v in symbols.items() if k!='#PWR01'}:raise RuntimeError('XML symbol or pin mismatch')
            vals={ref:exported[ref][1] for ref in values};assert vals==values
            after,v=measure(work,'from_xml',vals,actual)
            assert len(u)==len(v) and all(x[0]==y[0] for x,y in zip(u,v))
            delta=max(abs(x[1]-y[1]) for x,y in zip(u,v));assert delta<1e-6 and 900<=after<=1100
            row=dict(task=BOARD,attempt=i,passed=True,R=vals['R1'],C=vals['C1'],before=before,xml=after,analytic=1/(2*math.pi*_spice_number(vals['R1'])*_spice_number(vals['C1'])),samples=len(v),max_delta_db=delta,matched_pins=len(actual),calls=len(meter.log))
            save(work/'mapping.json',dict(generated=wiring,from_xml=actual));table(R2/'board.csv',[row]);print(row);return
        table(R2/'board.csv',[dict(task=BOARD,attempt=3,passed=False,calls=len(meter.log))])
    finally:save(root/'meter.json',meter.log)

if __name__=='__main__' and sys.argv[1:]==['--live']:
    from shared_spice_evaluator import _spice_number
    run()
