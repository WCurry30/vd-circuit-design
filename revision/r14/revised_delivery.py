"""Deterministic symbol projection of accepted SPICE. No task reference circuits or model calls."""
import re,json,uuid,subprocess,sys
from collections import Counter,defaultdict
from archive import ROOT,OUT,read,trials,deck,CASES
from schematic_check import SchematicGenerator,export
from revised_policy import R1,save_rows,statements,heading,evaluate_text
from paired_stats import rows

# Model-port order -> physical pin, verified using the embedded library pin names.
PORTS={'LM2904':[('3','+'),('2','-'),('8','V+'),('4','V-'),('1','~')],
       '1N4733A':[('2','A'),('1','K')],'LED':[('2','A'),('1','K')],
       'R':[('1','~'),('2','~')],'C':[('1','~'),('2','~')]}


def project(text,retrieved,bindings):
    links={x['spice_reference'].upper():x['physical_uid'] for x in bindings if x['spice_reference']}
    symbols={};fixture=[];devices=[];nets={};issues=[];mappings=[]
    lines=statements(heading(text))
    used=set();refs={x[0] for x in lines}
    # Permit the second channel only for a single dual package with matching rails.
    amps=[x for x in lines if x[0].startswith('X') and x[-1]=='LM2904']
    dual=[u for u,v in retrieved.items() if v and v.get('lib_id')=='LM2904']
    shared=(len(dual)==1 and len(amps)==2 and amps[0][3:5]==amps[1][3:5]
            and all(links.get(x[0],dual[0])==dual[0] for x in amps))
    for row in lines:
        ref=row[0];family=ref[0]
        if family=='V' or ref=='RLOAD':fixture.append(row);continue
        lib=family if family in 'RC' else row[-1] if family in 'XD' else None
        uid=links.get(ref);source='bound';info=retrieved.get(uid) or {}
        symbolic = False
        if family=='Q' and len(row)==5 and row[4]=='2N2222':
            def compatible(part):
                return bool(part and re.fullmatch(r'Q_NPN_[BCE]{3}', part['lib_id']))
            if not uid:
                opts=[k for k,v in retrieved.items() if compatible(v) and k not in used and not any(k==u and r in refs for r,u in links.items())]
                if len(opts)==1:
                    uid=opts[0];info=retrieved[uid];source='unique_unused'
            if not compatible(info):
                issues.append(ref+':unverified_transistor:'+str(info.get('lib_id')));continue
            symbolic=True;lib=info['lib_id']
        if lib and uid and info.get('lib_id')!=lib:
            issues.append(f"{ref}:model_mismatch:{info.get('lib_id')}!={lib}");continue
        if not symbolic and (not lib or lib not in PORTS):
            issues.append(ref+':unsupported_model_or_ports');continue
        second=shared and lib=='LM2904' and row is amps[1]
        if shared and lib=='LM2904':
            uid=dual[0];info=retrieved[uid];source='shared_B' if second else 'shared_A'
        if not uid:
            candidates=[k for k,v in retrieved.items() if v and v['lib_id']==lib and k not in used and not any(k==u and r in refs for r,u in links.items())]
            if len(candidates)==1:uid=candidates[0];source='unique_unused'
            elif family in 'RC':
                # Use a new instance only if all available symbols for the generic device agree.
                options=[v for v in retrieved.values() if v and v['lib_id']==lib]
                if len({v['raw_symbol_definition'] for v in options})==1:
                    uid='AUX'+str(len(devices)+1);info=options[0];source='generic_copy'
                    if uid in retrieved:raise ValueError('auxiliary ID conflict')
            if uid and source!='generic_copy':info=retrieved[uid]
        if not uid or (uid in used and not second) or info.get('lib_id')!=lib:
            issues.append(ref+':unresolved_binding');continue
        used.add(uid)
        if symbolic:
            order=lib.split('_')[-1]
            if set(order)!=set('BCE'):
                issues.append(ref+':invalid_BJT_order');continue
            ports=[(str(order.index(role)+1),role) for role in 'CBE']
        else:ports=PORTS[lib]
        raw=info.get('raw_symbol_definition','')
        if second:ports=[('5','+'),('6','-'),('8','V+'),('4','V-'),('7','~')]
        names={num:name for name,num in re.findall(r'\(name\s+"([^"]+)".*?\(number\s+"([^"]+)"',raw,re.S)}
        if len(row)!=len(ports)+2 or any(names.get(n)!=v for n,v in ports):
            issues.append(ref+':symbol_port_conflict');continue
        if not all(re.fullmatch(r'[A-Za-z0-9_.+\-]+',k) for k in [uid,*row]):
            issues.append(ref+':unsupported_expression');continue
        pins=[uid+':'+n for n,_ in ports]
        for p,net in zip(pins,row[1:-1]):
            if p in nets and not (second and p.split(':')[1] in {'4','8'} and nets[p]==net):raise ValueError('pin assigned twice')
            nets[p]=net
        symbols[uid]=info;devices.append([ref,pins,row[-1]])
        mappings.append(dict(ref=ref,uid=uid,lib=lib,source=source,symbol_only=symbolic,connections=dict(zip(pins,row[1:-1]))))
    return dict(nets=nets,devices=devices,fixture=fixture,issues=issues,mappings=mappings),symbols


def draw(spec,symbols,sch):
    if spec['issues']:raise ValueError('unresolved device')
    libs={};body=[];sheet=uuid.uuid4();slot=0
    for ref,pp,value in spec['devices']:
        uid=pp[0].split(':')[0];info=symbols[uid];lib=info['lib_id'];raw=info['raw_symbol_definition']
        embedded=raw.replace(f'(symbol "{lib}"',f'(symbol "Project_Lib:{lib}"',1)
        if embedded==raw or libs.setdefault(lib,embedded)!=embedded:raise ValueError('symbol conflict')
        xy=SchematicGenerator()._parse_pins_from_sexpr(raw)
        second=lib=='LM2904' and pp[0].endswith(':5')
        for unit in ([2] if second else [1,3] if lib=='LM2904' else [1]):
            x=34.29+48.26*(slot%5);y=31.75+44.45*(slot//5);slot+=1
            if y>180:raise ValueError('page full')
            body.append(f'''(symbol (lib_id "Project_Lib:{lib}") (at {x:.3f} {y:.3f} 0) (unit {unit}) (uuid {uuid.uuid4()})
              (property "Reference" "{uid}" (at {x:.3f} {y-12.7:.3f} 0) (effects (font (size 1.27 1.27))))
              (property "Value" "{value}" (at {x:.3f} {y+12.7:.3f} 0) (effects (font (size 1.27 1.27))))
              (instances (project "design" (path "/{sheet}" (reference "{uid}") (unit {unit})))) )''')
            for p in pp:
                num=p.split(':')[1]
                if (lib=='LM2904' and num in ('8','4'))!=(unit==3):continue
                dx,dy=xy[num];angle=180 if dx<0 else 0
                body.append(f'''(global_label "{spec['nets'][p]}" (shape bidirectional) (at {x+dx:.3f} {y-dy:.3f} {angle})
                   (effects (font (size 1.27 1.27)) (justify {'right' if angle else 'left'})) (uuid {uuid.uuid4()}))''')
    sch.write_text(f'(kicad_sch (version 20231120) (generator "revised1") (uuid {sheet}) (paper "A4") (lib_symbols\n'+'\n'.join(libs.values())+')\n'+'\n'.join(body)+'\n(sheet_instances (path "/" (page "1"))))\n')


def roundtrip(spec,symbols,case,folder):
    # The XML is the only source of pin connectivity and component values on the return path.
    sch=folder/'design.kicad_sch';draw(spec,symbols,sch);components,nets=export(sch)
    if nets!=spec['nets'] or set(components)!=set(symbols):raise ValueError('XML connectivity or symbol count changed')
    rows=[]
    for ref,pp,expected in spec['devices']:
        uid=pp[0].split(':')[0];part,value=components[uid]
        if part!=symbols[uid]['lib_id'] or value!=expected:raise ValueError('XML value or library ID changed')
        rows.append([ref,*[nets[p] for p in pp],value])
    wire='* From KiCad XML plus external test fixture\n'+'\n'.join(' '.join(x) for x in spec['fixture']+rows)+'\n.end\n'
    ev=evaluate_text(wire,case,folder/'remapped');return ev.passed


def metrics(folder):
    return [x['result']['measured'] for x in read(folder/'joint_evaluation.json')['numerical']['checks']]


def run():
    root=R1/'sheets';root.mkdir();result=[];opamps=[]
    old={(x['model'],x['task'],int(x['repeat']),x['reference']):x for x in rows('ground_scope.csv')}
    for (m,t,r,a),f,j,end in trials():
        if a!='full' or not j['passed']:continue
        work=root/m/t/str(r);work.mkdir(parents=True)
        spec,symbols=project(deck(f,end),read(f/'retrieved.json'),read(f/'component_bindings.json'))
        (work/'projection.json').write_text(json.dumps(spec,indent=2))
        status='blocked';reason=' '.join(spec['issues']);before=metrics(f/f"attempt_{end['attempt']}/evaluation");after=[];normalized=before
        if heading(deck(f,end))!=deck(f,end):
            evaluate_text(heading(deck(f,end)),CASES[t],work/'before_xml')
            normalized=metrics(work/'before_xml')
        if not reason:
            try:
                passed=roundtrip(spec,symbols,CASES[t],work)
                after=metrics(work/'remapped')
                same=bool(normalized) and len(normalized)==len(after) and all(x is not None and y is not None and abs(x-y)<1e-6 for x,y in zip(normalized,after))
                status='pass' if passed and same else 'metric_mismatch'
            except (ValueError,KeyError,subprocess.TimeoutExpired) as err:status='export_error';reason=str(err)[:160]
        result.append(dict(model=m,task=t,repeat=r,status=status,reason=reason,original=before,before_xml=normalized,from_xml=after,bindings=' '.join(x['source'] for x in spec['mappings']),archive=str(f.relative_to(ROOT))))
        for x in spec['mappings']:
            if x['lib']!='LM2904':continue
            prev=old.pop((m,t,r,x['ref']));p=x['uid']+(':5' if x['source']=='shared_B' else ':3')
            assert x['connections'][p]==prev['input_plus']
            opamps.append(dict(model=m,task=t,repeat=r,ref=x['ref'],uid=x['uid'],previous=prev['status'],method=x['source'],positive=x['connections'][p],ground=prev['ground_pins']=='3',roundtrip=status))
    assert not old,old
    print(len(result),Counter(x['status'] for x in result));print(Counter((x['previous'],x['ground'],x['roundtrip']) for x in opamps))
    save_rows('roundtrip',result);save_rows('opamps',opamps)

if __name__=='__main__':run()
