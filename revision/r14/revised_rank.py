"""Re-score the fixed BGE choices on the revised catalog. Separate fresh lookup drift."""
import json
from statistics import mean
from functools import lru_cache
from revised_catalog import ROOT,Catalog,read,covered,requirements,data_of,bootstrap,save_rows
from paired_stats import rows


def run():
    catalog=Catalog();fresh=lru_cache(None)(catalog.search);cache={};gold={};full={};audit=[]
    for row in rows('revised1/component_rows.csv'):
        if row['arm']=='no_exact_match':continue
        m,t=row['model'],row['task'];f=ROOT/row['source'];gold[m,t]=read(f)['golden_components']
        if row['arm']=='full':full[m,t]=row
        for e in read(f.parent/'retrieved.json'):
            q=e['query'];part=data_of(e['result']);prior=(part or {}).get('lib_id');current=catalog.resolve(q,part)[0];updated=(current or {}).get('lib_id')
            assert cache.setdefault((m,q),(prior,updated))==(prior,updated)
            live=(fresh(q)['data'] or {}).get('lib_id')
            audit.append(dict(model=m,task=t,arm=row['arm'],query=q,old=prior,frozen=updated,live=live,different=updated!=live))
    results=[];pairs={}
    for encoder in ('bge_zh','bge_en'):
        for x in rows('rank_'+encoder+'.csv'):
            key=m,t=x['model'],x['task'];group=encoder+('_on' if x['bonus']=='True' else '_off');hits=[];lookup=[]
            for q,old in json.loads(x['queries']):
                live=(fresh(q)['data'] or {}).get('lib_id');lookup.append(live)
                if (m,q) in cache:
                    prior,updated=cache[m,q];assert prior==old
                else:
                    # The earlier BGE scan saved IDs only for previously unseen strings.
                    # Preserve its actual nearest neighbor unless a new explicit rule applies.
                    part,route=catalog.resolve(q,None)
                    if route!='previous':updated=(part or {}).get('lib_id')
                    elif old and requirements(q)[1]:
                        prior=catalog.exact(old);assert prior is not None,(q,old)
                        updated=(catalog.resolve(q,prior)[0] or {}).get('lib_id')
                    else:updated=old
                hits.append(updated)
            def recall(ids):return mean(int(covered(g,[dict(lib_id=i) for i in ids if i])) for g in gold[key])
            new=recall(hits);observed=recall(lookup)
            if group=='bge_zh_on':assert new==float(full[key]['revised'])
            row=dict(model=m,task=t,layer=x['layer'],group=group,selected=x['selected'],old=x['recall'],revised=new,live=observed,drift=hits!=lookup)
            results.append(row);pairs.setdefault(group,{})[key]=row
    summary=[]
    for group in pairs:
        for layer in ('board','electrical'):
            sub=[(x,pairs['bge_zh_on'][key]) for key,x in pairs[group].items() if x['layer']==layer]
            summary.append(dict(group=group,layer=layer,old_pct=100*mean(float(x['old']) for x,y in sub),revised_pct=100*mean(x['revised'] for x,y in sub),live_pct=100*mean(x['live'] for x,y in sub),**bootstrap([(x['task'],100*(x['revised']-y['revised'])) for x,y in sub])))
    assert len(results)==1200
    for label,records in [('lookup_audit',audit),('revised_rank',results),('rank_summary',summary)]:save_rows(label,records)
    print('lookup drift',sum(x['different'] for x in audit),len(audit))

if __name__=='__main__':run()
