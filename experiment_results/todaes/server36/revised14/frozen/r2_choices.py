"""Compare first vs two vs three ranked candidates on the same saved candidate pools."""
from statistics import mean
from functools import lru_cache
from collections import Counter
from paired_stats import rows,bootstrap
from revised_catalog import covered
from r2_board_bound import BoardCatalog
from r2_structured import connector_query
from r2_common import ROOT,R2,read,table,json,save


def run():
    catalog=BoardCatalog();lookup=lru_cache(None)(catalog.search);details=[];summaries=[];queries={}
    for x in rows('revised1/component_rows.csv'):
        if x['arm']!='full':continue
        path=ROOT/x['source'];obj=read(path.parent/'candidates.json');gold=read(path)['golden_components']
        valid=[p for p in obj['candidates'] if p['data']];assert max(valid,key=lambda p:p['score'])['index']==int(x['selected'])
        out=dict(model=x['model'],task=x['task'],layer=x['layer'],archive=x['source'])
        for count in (1,2,3):
            pool=[p for p in valid if p['index']<count];best=max(pool,key=lambda p:p['score']) if pool else None
            parts=[];missing=[]
            for c in (best['data']['components'] if best else []):
                q=connector_query(c);v=lookup(q)['data'] if q else None
                queries[q or '<conflict>']=(v or {}).get('lib_id')
                if v:parts.append(v)
                else:missing.append(c['search_query'])
            out[f'choice{count}']=best['index'] if best else None;out[f'recall{count}']=mean(int(covered(g,parts)) for g in gold);out[f'missing{count}']=json.dumps(missing,ensure_ascii=False)
        details.append(out)
    assert len(details)==300
    for layer in ('board','electrical'):
        sub=[x for x in details if x['layer']==layer]
        for k in (1,2,3):
            summaries.append(dict(layer=layer,k=k,recall_pct=100*mean(x['recall'+str(k)] for x in sub),changed=sum(x['choice'+str(k)]!=x['choice3'] for x in sub),**bootstrap([(x['task'],100*(x['recall'+str(k)]-x['recall3'])) for x in sub])))
    table(R2/'choices.csv',details);table(R2/'choices_summary.csv',summaries);save(R2/'lookup_ids.json',queries)
    print('done',len(details),len(queries))

if __name__=='__main__':run()
