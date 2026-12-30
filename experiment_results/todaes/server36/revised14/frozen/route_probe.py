"""Separate ground-wire overlap from missing labels with the archived symbol/layout code."""
from schematic_check import read,run,SchematicGenerator,uuid


def probe(folder,sch,local_ground):
    spec=read(folder/'expected.json')
    gen=SchematicGenerator()
    gen.load_data(folder/'observed_updated_retrieved.json',folder/'expected.json')
    for _,pp,value in spec['devices']:
        gen.retrieved_data[pp[0].split(':')[0]]['planned_value']=value
    gen.process_and_layout()
    if local_ground:
        gen.parsed_wires=[w for w in gen.parsed_wires if w['to']!='GND']
    gen.route_connections()
    gen.generate_kicad_file(sch)
    labels=[]
    for net,pins in spec['nets'].items():
        if net in ('IN','VCC') or (net=='0' and not local_ground):continue
        # One label cannot bridge disconnected signal wires. Replace every ground stub only in the second arm.
        for p in (pins if net=='0' else pins[:1]):
            ref,num=p.split(':');x,y=gen.abs_pins[ref][num]
            labels.append(f'(global_label "{net}" (shape bidirectional) (at {x:.4f} {y:.4f} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid {uuid.uuid4()}))')
    sch.write_text(sch.read_text().rstrip()[:-1]+'\n'.join(labels)+')')

if __name__=='__main__':
    run('all_labels',lambda f,s:probe(f,s,False))
    run('local_ground',lambda f,s:probe(f,s,True))
