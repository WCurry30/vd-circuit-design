"""Score four submission planning variants; preserve live retrieval IDs separately from repeats."""
from run19 import ROOT,design,r6_run,b,read,save,revised_catalog,sys,shutil
from component50 import NoDirectLookup,covered
from r9_summary import write
from statistics import mean
import json
class VectorCatalog(r6_run.Catalog):
    def resolve(self,q,previous,exact=True):return super().resolve(q,previous,False)

def score(tag,output):
    base=ROOT/tag;src=base/'live/selection';out=base/output;out.mkdir();b.install()
    revised_catalog.ROOT=out;shutil.copytree(b.ROOT/'scratch_db',out/'scratch_db')
    cat=r6_run.Catalog();off=VectorCatalog();off.original.enable_exact_match=False
    off.original.collection=NoDirectLookup(off.original.collection)
    assert cat.original.enable_exact_match
    rows=[];delta=[];parts=[]
    for t,x in design.items():
        for mode in ('full','first','no_elaboration','no_exact'):
            d=src/('no_elaboration' if mode=='no_elaboration' else 'full')/t/'full'
            c=read(d/'candidates.json');idx=0 if mode=='first' else c['selected']
            plan=next((a['plan'] for a in c['candidates'] if a['index']==idx and 'plan' in a),None)
            lib=(off if mode=='no_exact' else cat).parts(plan) if plan else {}
            if mode in ('full','no_elaboration'):
                saved=read(d/'retrieved.json') if (d/'retrieved.json').is_file() else None
                assert not plan or saved is not None
                saved=saved or {}
                for uid in sorted(set(lib)|set(saved)):
                    old=(saved.get(uid) or {}).get('lib_id');new=(lib.get(uid) or {}).get('lib_id')
                    if old!=new:delta.append(dict(task=t,mode=mode,uid=uid,original=old,repeat=new))
                lib=saved
            hits=[v for v in lib.values() if v];ids=[v['lib_id'] if v else None for v in lib.values()];ok=[bool(covered(g,hits)) for g in x['gold']]
            for item in plan['components'] if plan else []:
                uid=item['uid'];v=lib[uid];parts.append(dict(task=t,mode=mode,uid=uid,query=item['search_query'],lib_id=v['lib_id'] if v else '',library=v['source_library'] if v else ''))
            rows.append(dict(task=t,layer=x['layer'],mode=mode,selected=idx,valid=int(bool(plan)),queries=len(lib),hits=len(hits),rhr=len(hits)/len(lib) if lib else 0,recall=mean(ok),complete=int(bool(lib and all(lib.values()))),gold=json.dumps(x['gold']),covered=json.dumps(ok),ids=json.dumps(ids)))
    assert len(rows)==200
    write(out/'planning.csv',rows);write(out/'parts.csv',parts);save(out/'drift.json',delta)
    print('COMPLETE',tag,len(rows),len(delta))
if __name__=='__main__':score(*sys.argv[1:])
