"""Re-score selected plans from frozen replies. Never send a model request."""
from select17 import D,V,ROOT,read,save,install,PRO,r6_run,r2_common,sys,deepcopy
from r9_summary import write
from component50 import NoDirectLookup,covered,score_candidate
from plan12 import choose
from rank_replay import SentenceTransformer,ZeroSemantic
from functools import lru_cache
from statistics import mean
import json,random

tasks=read(D/'design.json')['tasks']
assert len(list(D.glob('*/*/complete.json')))==150
Catalog=r6_run.Catalog
class VectorCatalog(Catalog):
    # Preserve shape constraints, but leave normal queries a vector fallback when ID lookup is disabled.
    def resolve(self,q,previous,exact=True):
        return super().resolve(q,previous,False)
class VectorChecked(VectorCatalog):
    @lru_cache(None)
    def exact(self,q):
        if not q:return None
        hit=self.original.search_component(q,expected_query=q)
        v=hit.get('data') if hit.get('status')=='success' else None
        return v if v and v['lib_id']==q else None

on=install(PRO['model']);reg=Catalog();off=VectorCatalog();fallback=VectorChecked()
for c in (reg,off,fallback):c.original.enable_exact_match=False
for c in (off,fallback):c.original.collection=NoDirectLookup(c.original.collection)
assert on.original.enable_exact_match
zh=r2_common.CircuitPlannerFinal.__new__(r2_common.CircuitPlannerFinal);zh.prm_model=r2_common.encoder()
en=r2_common.CircuitPlannerFinal.__new__(r2_common.CircuitPlannerFinal);en.prm_model=SentenceTransformer(str(ROOT.parents[2]/'deps/bge-small-en-v1.5'))
rows=[];parts=[];scores=[]

def evaluate(mode,cs,idx,cat=on):
    c=next((v for v in cs['candidates'] if v['index']==idx and 'plan' in v),None)
    plan=c['plan'] if c else None
    lib=cat.parts(plan) if plan else {}
    hits=[v for v in lib.values() if v]; ids=[v['lib_id'] if v else None for v in lib.values()]
    match=[bool(covered(g,hits)) for g in x['gold']]
    if mode=='no_elaboration_live':
        lib=read(D/'no_elaboration'/t/'full/retrieved.json') or {}
        hits=[v for v in lib.values() if v];ids=[v['lib_id'] if v else None for v in lib.values()];match=[bool(covered(g,hits)) for g in x['gold']]
    if mode in ('full','no_elaboration'):
        expected=read(ROOT/'stable1/selection'/mode/t/'full/retrieved.json') or {}
        assert expected==read(ROOT/'stable2/selection'/mode/t/'full/retrieved.json')
        assert ids==[z['lib_id'] if z else None for z in expected.values()] and idx==cs['selected']
    for item,v in zip(plan['components'] if plan else [],lib.values()):
        parts.append(dict(task=t,mode=mode,uid=item['uid'],query=item['search_query'],lib_id=v['lib_id'] if v else '',library=v['source_library'] if v else ''))
    rows.append(dict(task=t,layer=x['layer'],mode=mode,selected=idx,valid=int(bool(c)),queries=len(lib),hits=len(hits),rhr=len(hits)/len(lib) if lib else 0,recall=mean(match),complete=int(bool(lib and all(lib.values()))),gold=json.dumps(x['gold']),covered=json.dumps(match),ids=json.dumps(ids)))

for t,x in tasks.items():
    src=D/'full'/t/'full';cs=read(src/'candidates.json');idx=cs['selected']
    simple=read(D/'no_elaboration'/t/'full/candidates.json');llm=read(D/'chooser'/t/'pure/choice.json')['index']
    evaluate('full',cs,idx);evaluate('first',cs,0);evaluate('no_elaboration',simple,simple['selected']);evaluate('chooser',cs,llm);evaluate('no_elaboration_live',simple,simple['selected'])
    evaluate('registry_off',cs,idx,reg);evaluate('no_exact',cs,idx,off);evaluate('off_vector_checked',cs,idx,fallback)
    candidates={n:[] for n in ('zh_bonus','zh_only','en_bonus','en_only')}
    for c in cs['candidates']:
        if 'plan' not in c:continue
        answer=read(src/f"planning_{c['index']+2}/response.json")['choices'][0]['message']['content'].strip()
        clean=zh._clean_and_repair_json(answer);data=r2_common.parse(clean)
        bonus=score_candidate(ZeroSemantic(),cs['summary'],dict(data=data,cleaned=clean))
        z=zh.semantic_prm_score(cs['summary'],clean);e=en.semantic_prm_score(cs['summary'],clean)
        assert abs(z+bonus-c['score'])<1e-5,(t,z,bonus,c['score'])
        scores.append(dict(task=t,layer=x['layer'],index=c['index'],zh=z,en=e,bonus=bonus,score=c['score']))
        for mode,score in [('zh_bonus',c['score']),('zh_only',z),('en_bonus',e+bonus),('en_only',e)]:candidates[mode].append(dict(c,score=score))
    for mode,v in candidates.items():
        chosen,_=choose(v,on,x['requirement']);j=chosen['index'] if chosen else None
        if mode=='zh_bonus':assert j==idx
        else:evaluate(mode,cs,j)
    print('SCORED',t)
summary=[]
for layer in ('board','electrical'):
    full={r['task']:r for r in rows if r['layer']==layer and r['mode']=='full'}
    for mode in dict.fromkeys(r['mode'] for r in rows):
        g=[r for r in rows if r['layer']==layer and r['mode']==mode];assert len(g)==len(full)
        diff=[full[r['task']]['recall']-r['recall'] for r in g]
        rng=random.Random(24031);draws=sorted(sum(rng.choices(diff,k=len(g)))/len(g) for _ in range(10000))
        summary.append(dict(layer=layer,mode=mode,n=len(g),valid=sum(r['valid'] for r in g),recall=mean(r['recall'] for r in g),rhr=mean(r['rhr'] for r in g),complete=sum(r['complete'] for r in g),changed=sum(full[r['task']]['selected']!=r['selected'] for r in g),wins=sum(d>0 for d in diff),losses=sum(d<0 for d in diff),full_minus=mean(diff),lo=draws[249],hi=draws[9749]))
out=ROOT/sys.argv[1];out.mkdir()
for key,table in [('planning',rows),('planning_summary',summary),('planning_parts',parts),('scores',scores)]:write(out/(key+'.csv'),table)
print('COMPLETE',len(rows),len(parts),len(scores))
