"""No new generations. Normalize singleton role names, only if UID and symbol agree."""
from r2_board_uid import decode,validate,draw,measure,export,read,parse,BOARD,R2,math,save,table,_spice_number
from collections import Counter


def project(source,work):
    parts=read(source.parent/'retrieved.json');obj=parse(read(source/'response.json')['choices'][0]['message']['content'])
    aliases={};counts=Counter(x['lib_id'] for x in parts.values())
    for uid,item in obj.items():
        lib=parts[uid]['lib_id']
        if lib in ('C','R') and counts[lib]==1 and item['role']==lib and uid==lib+'1':
            aliases[uid]=[lib,uid];item['role']=uid
    mapping=decode(obj,parts);symbols,values,nets=validate(mapping,parts)
    pins={f'{ref}:{j}':('0' if net=='GND' else net) for ref,ls in nets.items() if ref!='G' for j,net in enumerate(ls,1)}
    work.mkdir();save(work/'input.json',dict(source=str(source.relative_to(R2)),role_aliases=aliases,mapping=mapping))
    before,u=measure(work,'generated',values,pins);sch=work/'design.kicad_sch';draw(sch,symbols,values,nets)
    exported,actual=export(sch);assert actual==pins and len(actual)==8
    assert {k:v[0] for k,v in exported.items()}=={k:v['lib_id'] for k,v in symbols.items() if k!='#PWR01'}
    vals={ref:exported[ref][1] for ref in values};assert vals==values
    after,v=measure(work,'from_xml',vals,actual);assert len(u)==len(v) and all(x[0]==y[0] for x,y in zip(u,v))
    delta=max(abs(x[1]-y[1]) for x,y in zip(u,v));assert delta<1e-6 and 900<=before<=1100 and 900<=after<=1100
    save(work/'xml_pins.json',actual)
    return dict(task=BOARD,source=source.name,passed=True,R=vals['R1'],C=vals['C1'],before=before,xml=after,analytic=1/(2*math.pi*_spice_number(vals['R1'])*_spice_number(vals['C1'])),samples=len(v),max_delta_db=delta,matched_pins=len(actual),new_calls=0)

if __name__=='__main__':
    root=R2/'board_export';root.mkdir()
    records=[project(f,root/f.name) for f in sorted((R2/'board_uid'/BOARD/'full').glob('generation_*'))]
    table(R2/'board_export.csv',records);print(records[0])
