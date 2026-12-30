"""KiCad round trip of archived designs with injected pin mappings. No model calls."""
import contextlib, json, re, subprocess, sys, uuid
from xml.etree import ElementTree as ET
from archive import ROOT, OUT, CASES, read, write
DEPS=ROOT/'deps'
K8=DEPS/'k8/usr'
sys.path[:0]=[str(DEPS/'py'),str(ROOT/'revision/r14/development'),str(ROOT/'framework')]
from generate_schematic import SchematicGenerator
from unified_benchmark import evaluate_candidate


def render_legacy(folder,sch):
    gen=SchematicGenerator()
    gen.load_data(folder/'observed_updated_retrieved.json',folder/'observed.json')
    gen.process_and_layout()
    gen.route_connections()
    gen.generate_kicad_file(sch)


def export(sch):
    xml=sch.with_suffix('.xml')
    result=subprocess.run([K8/'bin/kicad-cli','sch','export','netlist','--format','kicadxml','-o',xml,sch],
        env=dict(PATH='/usr/bin:/bin',HOME=str(DEPS/'home'),LD_LIBRARY_PATH=str(K8/'lib/x86_64-linux-gnu'),LANG='C.UTF-8'),
        capture_output=True,text=True,timeout=25)
    sch.with_suffix('.log').write_text(result.stdout+result.stderr)
    if result.returncode:raise ValueError(result.stderr[:250])
    root=ET.parse(xml)
    components={c.get('ref'):(c.find('libsource').get('part'),c.findtext('value')) for c in root.findall('./components/comp')}
    nets={}
    for n in root.findall('./nets/net'):
        for node in n.findall('node'):
            p=node.get('ref')+':'+node.get('pin')
            if p in nets:raise ValueError('duplicate pin '+p)
            name=n.get('name').lstrip('/')
            nets[p]='0' if name=='GND' else name
    return components,nets


def check(folder,mode,renderer):
    task=folder.parent.name
    work=folder/mode;work.mkdir(exist_ok=True)
    sch=work/'design.kicad_sch'
    spec=read(folder/'expected.json'); parts=read(folder/'observed_updated_retrieved.json')
    expected={p:n for n,pins in spec['nets'].items() for p in pins}
    row=dict(task=task,repeat=folder.name,mode=mode,status='export_error',parts='',pins='',missing='',extra='',merges='',splits='',bad_values='',wrong_ports='',metrics='',error='')
    try:
        with (work/'render.log').open('w') as stream,contextlib.redirect_stdout(stream):renderer(folder,sch)
        components,nets=export(sch)
    except (ValueError,KeyError,ET.ParseError,subprocess.TimeoutExpired) as e:
        row.update(error=str(e)[:250]);return row
    groups={k:{nets[p] for p in pins if p in nets} for k,pins in spec['nets'].items()}
    splits=[k for k,v in groups.items() if len(v)>1]
    merges=[(a,b) for a in groups for b in groups if a<b and groups[a]&groups[b]]
    fixture={n for x in spec['fixture'] for n in x[1:3]}
    wrong=[n for n in sorted(fixture) if groups.get(n)!= {n}]
    values=[];resolved=[];ids=set()
    for ref,pins,value in spec['devices']:
        uid=pins[0].split(':')[0];ids.add(uid)
        lib,actual=components.get(uid,(None,None))
        if lib!=parts[uid]['lib_id'] or str(actual).upper()!=value.upper():values.append(uid)
        resolved.append([ref,*[nets.get(p) for p in pins],actual])
    row.update(status='mismatch',parts=json.dumps(components),pins=json.dumps(nets),missing=' '.join(sorted(expected.keys()-nets.keys())),
        extra=' '.join(sorted(nets.keys()-expected.keys())),merges=str(merges),splits=' '.join(splits),bad_values=' '.join(values),wrong_ports=' '.join(wrong))
    if set(components)!=ids or expected.keys()!=nets.keys() or splits or merges or values or wrong:return row
    # All connections and device values below come from the export. Only test sources and load are reattached.
    deck=work/'from_xml.cir'
    deck.write_text('* KiCad XML + test fixture\n'+'\n'.join(' '.join(x) for x in spec['fixture']+resolved)+'\n.end\n')
    ev=evaluate_candidate(deck,CASES[task],work/'evaluation')
    def metrics(path):return [x['result']['measured'] for x in read(path/'joint_evaluation.json')['numerical']['checks']]
    after=metrics(work/'evaluation');before=metrics(folder/'expected')
    same=len(after)==len(before)>0 and all(x is not None and abs(x-y)<1e-6 for x,y in zip(after,before))
    row.update(status='pass' if ev.passed and same else 'simulation_mismatch',metrics=str(after))
    return row


def run(mode,renderer):
    rows=[check(f.parent,mode,renderer) for f in sorted((OUT/'ports').glob('*/*/expected.json'))]
    assert len(rows)==6
    write('kicad_'+mode+'.csv',rows)
    for x in rows:print(x['task'],x['repeat'],x['status'],x['error'][:100],x['metrics'])

def values_only(folder,sch):
    text=(folder/'legacy/design.kicad_sch').read_text()
    for _,pins,value in read(folder/'expected.json')['devices']:
        ref=pins[0].split(':')[0]
        pos=text.index(f'(property "Reference" "{ref}"')
        text=text[:pos]+text[pos:].replace('(property "Value" ""',f'(property "Value" "{value}"',1)
    sch.write_text(text)


def mark_one_output(folder,sch,source="values_only"):
    # Add one label at the first physical output pin, without adjusting any wires.
    text=(folder/source/'design.kicad_sch').read_text()
    ref,num=read(folder/'expected.json')['nets']['OUT'][0].split(':')
    instance=text[:text.index(f'(property "Reference" "{ref}"')].rsplit('(symbol (lib_id',1)[1]
    x,y=map(float,re.search(r'\(at ([0-9.]+) ([0-9.]+) 0\)',instance).groups())
    sym=read(folder/'observed_updated_retrieved.json')[ref]['raw_symbol_definition']
    dx,dy=SchematicGenerator()._parse_pins_from_sexpr(sym)[num]
    label=f'(global_label "OUT" (shape output) (at {x+dx:.4f} {y-dy:.4f} 0) (effects (font (size 1.27 1.27)) (justify left)) (uuid {uuid.uuid4()}))'
    sch.write_text(text.rstrip()[:-1]+label+')')


def known_pins(folder,sch):
    # Bypass the JSON cleanup entirely. Keep archived routing, including vertical ground stubs.
    spec=read(folder/'expected.json')
    gen=SchematicGenerator()
    gen.load_data(folder/'observed_updated_retrieved.json',folder/'expected.json')
    for _,pins,value in spec['devices']:
        gen.retrieved_data[pins[0].split(':')[0]]['planned_value']=value
    gen.process_and_layout()
    gen.route_connections()
    gen.generate_kicad_file(sch)
    mark_one_output(folder,sch,sch.parent.name)


if __name__=='__main__':
    run('legacy',render_legacy)
    run('values_only',values_only)
    run('one_label',mark_one_output)
    run('known_pins',known_pins)
