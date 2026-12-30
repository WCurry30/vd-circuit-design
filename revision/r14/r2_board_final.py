"""Frozen board retest, one fresh plan with indexed net declaration and singleton aliases."""
from r2_board_uid import decode,validate,draw,measure,export,read,parse,BOARD,R2,math,save,table,_spice_number,FINAL,Ledger,REQUEST,json,redact,sys
from r2_common import SharedCatalog
from r2_structured import prepare as plan_full


class BoardCatalog(SharedCatalog):
    def search(self,q):
        if q.strip().lower() in ('ground','ground symbol','gnd symbol','power:gnd'):q='GND'
        return super().search(q)
from collections import Counter


def expand(obj,parts,work):
    counts=Counter(p['lib_id'] for p in parts.values() if p);aliases={}
    for uid,entry in obj.items():
        lib=parts[uid]['lib_id']
        if lib in ('C','R') and counts[lib]==1 and uid==lib+'1' and entry['role']==lib:
            aliases[uid]=[lib,uid];entry['role']=uid
    save(work/'aliases.json',aliases)
    return decode(obj,parts)


def run():
    task=next(x for x in read(FINAL.parent/'component_studies/component_planning_50/statistics/tasks.json') if x['id']==BOARD)
    req=task['user_requirement'];seed=task['seed'];root=R2/'board_final';root.mkdir();folder=root/BOARD/'full'
    save(root/'protocol.json',dict(requirement=req,model=REQUEST,seed=seed,cap=7,planning_source='fresh, connector parameters and GND alias enabled',aliases='unique C/R matching UID C1/R1 only',tolerance_hz=[900,1100],sweep='200/dec 1..10^7 Hz',max_curve_delta_dB=1e-6,fixture='J1.1 input, J2.1 output, pin 2 ground',reference_wiring=False))
    meter=Ledger(root,[BOARD],['full'],True)
    try:
        plan,parts=plan_full(meter,BOARD,req,seed,folder,BoardCatalog());save(folder/'plan.json',plan);save(folder/'retrieved.json',parts)
        if not plan or not all(parts.values()):
            table(R2/'board_final.csv',[dict(task=BOARD,passed=False,calls=len(meter.log),reason='missing symbol')]);return
        brief={k:dict(lib_id=v['lib_id'],pins=[p['num'] for p in v['pins']],suggested=v.get('planned_value')) if v else None for k,v in parts.items()}
        print(brief,flush=True)
        messages=[dict(role='system',content='Generate the circuit netlist. Return a single JSON object indexed by the exact supplied UID strings. Each entry is an object with role, pins, value. Use roles J1 (input connector), J2 (output connector), R1 (resistor), C1 (capacitor), G (ground) once each. pins is an array of net names in order of physical pin number, using IN, OUT, GND. Connector test interface: pin 1 signal, pin 2 ground. value is a SPICE string for R1 and C1 (e.g. 2k or 5n, no trailing unit letters), otherwise empty. No prose.'),dict(role='user',content=plan['elaborated_requirement']+'\nPhysical UID to symbol table:\n'+json.dumps(brief)+'\nUse ONLY these top-level JSON keys: '+json.dumps(list(brief)))]
        for i in range(1,4):
            work=folder/f'attempt_{i}';work.mkdir()
            answer=meter.call(BOARD,'full','generation',messages,seed+i-1,response_format={'type':'json_object'}).choices[0].message.content
            try:
                wiring=expand(parse(answer),parts,work);symbols,values,nets=validate(wiring,parts)
                pins={f'{ref}:{j}':('0' if net=='GND' else net) for ref,ls in nets.items() if ref!='G' for j,net in enumerate(ls,1)}
                before,u=measure(work,'generated',values,pins)
                if not 900<=before<=1100:raise ValueError(f'cutoff {before} Hz outside 900 to 1100 Hz')
            except (ValueError,KeyError,TypeError,AttributeError) as e:
                why=redact(str(e))[:240];save(work/'error.json',dict(error=why));messages.extend([dict(role='assistant',content=answer),dict(role='user',content='Correct this error and return a complete JSON object: '+why)]);continue
            sch=work/'design.kicad_sch';draw(sch,symbols,values,nets);exported,actual=export(sch)
            if pins!=actual or {k:v[0] for k,v in exported.items()}!={k:v['lib_id'] for k,v in symbols.items() if k!='#PWR01'}:raise RuntimeError('XML symbol or pin mismatch')
            vals={ref:exported[ref][1] for ref in values};assert vals==values
            after,v=measure(work,'from_xml',vals,actual)
            assert len(u)==len(v) and all(x[0]==y[0] for x,y in zip(u,v))
            delta=max(abs(x[1]-y[1]) for x,y in zip(u,v));assert delta<1e-6 and 900<=after<=1100
            row=dict(task=BOARD,attempt=i,passed=True,R=vals['R1'],C=vals['C1'],before=before,xml=after,analytic=1/(2*math.pi*_spice_number(vals['R1'])*_spice_number(vals['C1'])),samples=len(v),max_delta_db=delta,matched_pins=len(actual),calls=len(meter.log))
            save(work/'mapping.json',dict(generated=wiring,from_xml=actual));table(R2/'board_final.csv',[row]);print(row);return
        table(R2/'board_final.csv',[dict(task=BOARD,attempt=3,passed=False,calls=len(meter.log))])
    finally:save(root/'meter.json',meter.log)

if __name__=='__main__' and sys.argv[1:]==['--live']:
    from shared_spice_evaluator import _spice_number
    run()
