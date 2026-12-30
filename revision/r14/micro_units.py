"""Measure parser behavior and replay only previously blocked capacitor units."""
import json,re,subprocess
from archive import trials,read,CASES,deck
from revised_delivery import R1,project,metrics,roundtrip,evaluate_text,save_rows,rows


def capacitance(value,work):
    assert re.fullmatch(r'\d+(?:\.\d+)?µ[Ff]?',value)
    plain=value.replace('µ','u')
    path=work/(value+'.cir')
    path.write_text(f'* parser check\nV1 n 0 DC 1\nC1 n 0 {value}\nC2 n 0 {plain}\n.control\nop\nprint @c1[capacitance] @c2[capacitance]\nquit\n.endc\n.end\n')
    result=subprocess.run(['ngspice','-n','-b',path],capture_output=True,text=True,timeout=15,check=True)
    path.with_suffix('.log').write_text(result.stdout+result.stderr)
    a,b=map(float,re.findall(r'@c[12]\[capacitance\]\s*=\s*([\de.+-]+)',result.stdout))
    assert a==b and abs(a-float(value.split('µ')[0])*1e-6)<1e-14
    return a


def run():
    out=R1/'micro_units';out.mkdir();records=[]
    blocked={(x['model'],x['task'],int(x['repeat'])) for x in rows('revised1/roundtrip.csv') if 'unsupported_expression' in x['reason']}
    for (m,t,r,a),f,j,end in trials():
        if a!='full' or (m,t,r) not in blocked:continue
        work=out/m/t/str(r);work.mkdir(parents=True);case=CASES[t]
        raw=deck(f,end);values={}
        def substitute(hit):
            prefix,value=hit.groups()
            if value not in values:values[value]=capacitance(value,work)
            return prefix+value.replace('µ','u')
        normalized,n=re.subn(r'(?im)^([ \t]*C\S+[ \t]+\S+[ \t]+\S+[ \t]+)(\d+(?:\.\d+)?µ[Ff]?)(?=[ \t]*$)',substitute,raw)
        assert n and evaluate_text(raw,case,work/'original').passed
        assert evaluate_text(normalized,case,work/'normalized').passed
        spec,symbols=project(normalized,read(f/'retrieved.json'),read(f/'component_bindings.json'))
        (work/'projection.json').write_text(json.dumps(spec,indent=2));assert roundtrip(spec,symbols,case,work)
        before,after,xml=[metrics(work/k) for k in ('original','normalized','remapped')]
        assert before==after and len(after)==len(xml) and max(abs(x-y) for x,y in zip(after,xml))<1e-6
        records.append(dict(model=m,task=t,repeat=r,capacitors=n,farads=json.dumps(values,ensure_ascii=False),original=before,normalized=after,xml=xml,passed=True))
    assert len(records)==len(blocked)==3
    save_rows('micro_units',records);print(records)

if __name__=='__main__':run()
