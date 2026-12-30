"""Verify the live ledger and isolate a title error, without changing any pass label."""
import json,ast
from collections import Counter
from revised_delivery import project,roundtrip,metrics
from pilot_revised import R1,read,save,CASES,LIMITS,REQUEST,MAX_CALLS,bindings_for
from revised_policy import save_rows,evaluate_text


def main():
    base=R1/'pilot_live';extra=R1/'parse_live';root=R1/'pilot_audit';root.mkdir()
    ledger=[];records=[];diagnoses=[];exported=[];summaries=[];attempts=[]
    for src,name in [(base,'meter.json'),(extra,'meter_extra.json')]:
        for row in read(src/name):
            prefix=src/row['task']/row['arm']/(row['stage']+'_'+str(row['ordinal']))
            req=read(prefix/'request.json');response=read(prefix/'response.json');usage=response['usage']
            assert row==read(prefix/'meter.json') and req['model']==response['model']==REQUEST
            assert row['tokens']==usage['total_tokens']==row['input']+row['output']
            assert req['extra_body']==dict(enable_thinking=False)
            ledger.append(dict(**row,path=str(prefix.relative_to(R1)),finish=response['choices'][0]['finish_reason'],seed=req['seed']))
        assert len(ledger)<=MAX_CALLS
        rows=read(src/'records.json');assert len(rows)==len(set((r['task'],r['arm']) for r in rows))==16
        for r in rows:
            t,a=r['task'],r['arm'];folder=src/t/a
            if not folder.exists():folder=base/t/a
            assert r==read(folder/'result.json')
            h=read(folder/'history.json');used=[z for z in ledger if z['task']==t and z['arm']==a]
            assert len(used)==r['calls']==r['planning']+r['generation'] and len(h)==r['generation']
            assert sum(z['tokens'] for z in used)==r['planning_tokens']+r['generation_tokens']
            assert r['planning']<=LIMITS[a][0] and len(h)<=3 and not any(z['passed'] for z in h[:-1])
            assert (bool(h) and h[-1]['passed'])==r['passed']
            selected=read(folder/'selection.json') if (folder/'selection.json').exists() else []
            calls=[]
            for i,x in enumerate(h,1):
                place=folder/f'attempt_{i}';f=place/'sandbox/generated.py'
                if selected and f.exists():
                    code=ast.parse(f.read_text());calls.extend(n.func.id for n in ast.walk(code) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in selected)
                if (src==extra and folder.parent.parent==base):continue
                norm=read(place/'normalization.json') if (place/'normalization.json').exists() else {}
                attempts.append(dict(task=t,arm=a,attempt=i,passed=x['passed'],feedback=x['feedback'][:800],renamed=json.dumps(norm.get('renamed')),path=str(place.relative_to(R1))))
                text=norm.get('normalized','')
                if text.startswith('Loaded 5.1V Zener Reference\n'):
                    d=root/t/a/str(i);new='* '+text
                    old=evaluate_text(text,CASES[t],d/'raw');after=evaluate_text(new,CASES[t],d/'commented')
                    assert old.passed==x['passed']
                    diagnoses.append(dict(task=t,arm=a,attempt=i,before=old.passed,after=after.passed,commented_metrics=metrics(d/'commented'),detail=(after.detail or '')[:240],path=str(d.relative_to(R1))))
            records.append(dict(phase=src.name,**r,selected=json.dumps(selected),helper_calls=' '.join(calls),source=str(folder.relative_to(R1))))
            if src==base and a in ('full','pure') and r['passed']:
                w=root/'sheets'/t/a;w.mkdir(parents=True);plan=read(folder/'plan.json');data=read(folder/'retrieved.json')
                place=folder/f'attempt_{len(h)}';text=read(place/'normalization.json')['normalized']
                spec,symbols=project(text,data,bindings_for(plan['components'],data));save(w/'projection.json',spec)
                before=metrics(place/'evaluation');after=[];ok=False
                if not spec['issues']:
                    ok=roundtrip(spec,symbols,CASES[t],w);after=metrics(w/'remapped')
                passed=ok and len(before)==len(after) and all(abs(v-z)<1e-6 for v,z in zip(before,after))
                exported.append(dict(task=t,arm=a,passed=passed,before=before,after=after,issues=spec['issues'],mapping=' '.join(x['source'] for x in spec['mappings']),path=str(w.relative_to(R1))))
        for arm in LIMITS:
            subset=[r for r in rows if r['arm']==arm];by_arm=[r for r in ledger if r['arm']==arm]
            summaries.append(dict(phase=src.name,arm=arm,**{k:sum(r[k] for r in subset) for k in ('passed','planning','generation','calls','planning_tokens','generation_tokens','cached_calls','cached_tokens','first_rename','last_rename')},**{k:sum(r[k] for r in by_arm) for k in ('input','output','tokens')}))
    assert len(ledger)==len({x['path'] for x in ledger})==50 and len(attempts)==sum(x['stage']=='generation' for x in ledger)
    for name,items in [('pilot_calls',ledger),('pilot_trials',records),('pilot_summary',summaries),('pilot_title',diagnoses),('pilot_attempts',attempts),('pilot_delivery',exported)]:save_rows(name,items)
    print(len(ledger),Counter(x['finish'] for x in ledger),len(attempts),len(exported))

if __name__=='__main__':main()
