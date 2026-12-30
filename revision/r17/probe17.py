from select17 import install,PRO,D,read,save,ROOT,sys
from collections import Counter
cat=install(PRO['model']);r=cat.original
q=next(c['search_query'] for c in read(D/'no_elaboration/board_test_12/full/plan.json')['components'] if c['uid']=='Y1')
vec=r.model.encode([r._optimize_query(q)]).tolist();items=[]
for n in (15,15,15,30,80):
    result=r.collection.query(query_embeddings=vec,n_results=n,include=['metadatas','distances'])
    matches=[dict(meta=m,score=1-d) for m,d in zip(result['metadatas'][0],result['distances'][0])]
    top=r._rerank_results('Crystal_Small',matches)
    view=[(m['meta']['lib_id'],m['score'],m['final_score']) for m in matches];print(n,view[:2]);items.append(view)
save(ROOT/f'probe_{sys.argv[1]}.json',dict(q=q,vector=vec,items=items))
