"""Diagnostic control only. Embed the original symbols and use explicit net labels at each pin."""
from schematic_check import SchematicGenerator,read,run
import uuid


def reference(folder,sch):
    spec=read(folder/'expected.json')
    pins={p:n for n,pp in spec['nets'].items() for p in pp}
    retrieved=read(folder/'observed_updated_retrieved.json')
    libraries={};instances=[];labels=[];sheet=uuid.uuid4()
    for i,(_,pp,value) in enumerate(spec['devices']):
        ref=pp[0].split(':')[0];data=retrieved[ref];lib=data['lib_id']
        raw=data['raw_symbol_definition']
        libraries[lib]=raw.replace(f'(symbol "{lib}"',f'(symbol "Project_Lib:{lib}"',1)
        positions=SchematicGenerator()._parse_pins_from_sexpr(raw)
        for unit in ([1,3] if lib=='LM2904' else [1]):
            cx=50.8*(i+1);cy=50.8 if unit==1 else 101.6
            instances.append(f'''(symbol (lib_id "Project_Lib:{lib}") (at {cx:.3f} {cy} 0) (unit {unit})
             (in_bom yes) (on_board yes) (uuid {uuid.uuid4()})
             (property "Reference" "{ref}" (at {cx:.3f} {cy-12.7:.3f} 0) (effects (font (size 1.27 1.27))))
             (property "Value" "{value}" (at {cx:.3f} {cy+12.7:.3f} 0) (effects (font (size 1.27 1.27))))
             (instances (project "design" (path "/{sheet}" (reference "{ref}") (unit {unit})))) )''')
            for p in pp:
                num=p.split(':')[1]
                if (num in ('8','4')) != (unit==3):continue
                dx,dy=positions[num];angle=180 if dx<0 else 0
                labels.append(f'''(global_label "{pins[p]}" (shape bidirectional) (at {cx+dx:.3f} {cy-dy:.3f} {angle})
                    (effects (font (size 1.27 1.27)) (justify {'right' if angle else 'left'})) (uuid {uuid.uuid4()}))''')
    sch.write_text(f'(kicad_sch (version 20231120) (generator "reference") (uuid {sheet}) (paper "A4")\n(lib_symbols\n'+
                   '\n'.join(libraries.values())+')\n'+'\n'.join(instances+labels)+'\n(sheet_instances (path "/" (page "1"))))\n')

if __name__=='__main__':run('reference',reference)
