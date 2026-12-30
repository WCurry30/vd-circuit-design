from select17 import install,PRO,D,read,save,ROOT,sys,ThreadPoolExecutor
from collections import Counter
import threading
cat=install(PRO['model']);r=cat.original
changes=read(ROOT/'stable1/changes.json');assert changes==read(ROOT/'stable2/changes.json')
qs=[]
for item in changes:
    if item['file']!='retrieved.json':continue
    plan=read(D/item['name']/item['task']/'full/plan.json');q=next(c['search_query'] for c in plan['components'] if c['uid']==item['uid']);qs.append(q)
vs=[r.model.encode([r._optimize_query(q)]).tolist() for q in qs];results=[]
def run(i):
    j=i%len(qs);barrier.wait(timeout=15)
    z=r.collection.query(query_embeddings=vs[j],n_results=15,include=['metadatas','distances'])
    m=[dict(meta=m,score=1-d) for m,d in zip(z['metadatas'][0],z['distances'][0])]
    return j,r._rerank_results(optimized[j],m)['meta']['lib_id']
optimized=[r._optimize_query(q) for q in qs]
for n in [1,8,1]:
    barrier=threading.Barrier(n)
    with ThreadPoolExecutor(n) as pool:rows=list(pool.map(run,range(96)))
    entries=[dict(q=q,workers=n,replies=Counter(a for k,a in rows if k==j)) for j,q in enumerate(qs)]
    results.extend(entries);print(entries)
save(ROOT/'stability.json',results)
