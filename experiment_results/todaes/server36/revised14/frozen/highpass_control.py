"""Board control: archived BOM, explicitly supplied RC topology and connector convention."""
import json,re,math,subprocess,uuid
from archive import FINAL,OUT,read,write
from schematic_check import export
from shared_spice_evaluator import _ac_trace,_cutoff_frequency


def values(component,kind):
    text=' '.join(str(component.get(k,'')) for k in ('value','description','search_query'))
    match=re.search(r'(\d+(?:\.\d+)?)\s*'+('nF' if kind=='C' else r'k(?:Ω|Ohm|\b)'),text,re.I)
    return match.group(1)+('n' if kind=='C' else 'k') if match else None


def draw(sch,parts,vals):
    libs={};body=[];sheet=uuid.uuid4()
    # J1 and J2 use 1=signal, 2=ground. Wiring comes from the requested topology.
    labels={'J1':['IN','GND'],'J2':['OUT','GND'],'C1':['IN','OUT'],'R1':['OUT','GND']}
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
    sch.write_text(f'(kicad_sch (version 20231120) (generator "control") (uuid {sheet}) (paper "A4") (lib_symbols\n'+'\n'.join(libs.values())+')\n'+'\n'.join(body)+'\n(sheet_instances (path "/" (page "1"))))\n')


def measure(folder,name,vals,pins):
    deck=folder/(name+'.cir');trace=folder/(name+'.dat')
    deck.write_text('* RC high-pass, AC test fixture on J1, sense J2\n'+
        f'VIN {pins["J1:1"]} {pins["J1:2"]} AC 1\n'+
        ''.join(f'{ref} {pins[ref+":1"]} {pins[ref+":2"]} {vals[ref]}\n' for ref in ('C1','R1'))+
        f'.control\nac dec 200 1 10000000\nwrdata {trace} vdb({pins["J2:1"]})\nquit\n.endc\n.end\n')
    subprocess.run(['ngspice','-b','-o',folder/(name+'.log'),deck],check=True,capture_output=True,timeout=20)
    samples=_ac_trace(trace)
    # Forward scan in the published low-pass helper cannot find the rising edge of a high-pass.
    try:_cutoff_frequency(samples)
    except ValueError:pass
    else:raise ValueError('unexpected falling edge')
    return _cutoff_frequency(samples[::-1]),samples


def main():
    root=FINAL.parent/'component_studies/component_planning_50';task='board_highpass_050'
    files=list((root/'raw_batches').glob(f'*/results/*/{task}/full/record.json'))+list((FINAL/'component_records').glob(f'*/*/{task}/full/record.json'))
    rows=[]
    for f in sorted(files):
        x=read(f);m=x['model'];folder=OUT/'highpass'/m;folder.mkdir(exist_ok=True,parents=True)
        plan=next(a for a in read(f.parent/'candidates.json')['candidates'] if a['index']==x['selected_index'])['data']['components']
        hits=read(f.parent/'retrieved.json');assert [v['search_query'] for v in plan]==[h['query'] for h in hits]
        data=[h['result']['data'] for h in hits];libs=[d['lib_id'] for d in data]
        row=dict(model=m,task=task,parts=' '.join(libs),recall=x['component_recall'],status='',C='',R='',before_hz='',xml_hz='',max_db_diff='',analytic_hz='');rows.append(row)
        if libs.count('Conn_01x02')!=2:row.update(status='wrong_connectors');continue
        if not {'C','R','GND'}<=set(libs):row.update(status='wrong_passive');continue
        c,r=[values(plan[libs.index(k)],k) for k in ('C','R')];row.update(C=c,R=r)
        if not c or not r:row.update(status='unspecified_values');continue
        js=[a for a in data if a['lib_id']=='Conn_01x02']
        parts=dict(J1=js[0],C1=data[libs.index('C')],R1=data[libs.index('R')],J2=js[1]);parts['#PWR01']=data[libs.index('GND')]
        vals=dict(C1=c,R1=r);sch=folder/'design.kicad_sch';draw(sch,parts,vals)
        exported,pins=export(sch)
        target={'J1:1':'IN','J1:2':'0','C1:1':'IN','C1:2':'OUT','R1:1':'OUT','R1:2':'0','J2:1':'OUT','J2:2':'0'}
        assert pins==target,(pins,target)
        assert {k:v[0] for k,v in exported.items()}=={k:v['lib_id'] for k,v in parts.items() if not k.startswith('#')}
        actual={k:exported[k][1] for k in vals};assert actual==vals
        before,u=measure(folder,'reference',vals,target);after,v=measure(folder,'from_xml',actual,pins)
        assert len(u)==len(v) and all(a[0]==b[0] for a,b in zip(u,v))
        err=max(abs(a[1]-b[1]) for a,b in zip(u,v));assert err<1e-6
        analytic=1/(2*math.pi*float(c[:-1])*float(r[:-1])*1e-6)
        row.update(status='control_match',before_hz=before,xml_hz=after,max_db_diff=err,analytic_hz=analytic)
    assert len(rows)==6
    write('highpass_control.csv',rows)

if __name__=='__main__':main()
