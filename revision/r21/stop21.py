"""Snapshot the transport stop, keeping incomplete groups out of the reviewed results."""
from pathlib import Path
from collections import Counter
import csv,json,sqlite3,sys
sys.path.insert(0,'revision/r19')
from run19 import OUT
from report17 import price
root=OUT/'revised21'
read=lambda p:json.loads(p.read_bytes())
db=sqlite3.connect((root/'checkpoint402/replay.sqlite').as_uri()+'?mode=ro',uri=True)
ids=set(r[0] for r in db.execute("select response_id from raw where batch='revised21'"))
ledger=[]
requests=Counter(x.split()[0] for x in (root/'requests.log').read_text().splitlines())
for tag,items in read(root/'scope.json')['jobs'].items():
    for k,t,arms in items:
        path=root/tag/'live/main'/k/t
        for a in arms:
            folder=path/a
            replies=0;fees=0;tokens=0;retry=0;denied=0
            for f in folder.glob('generation_*/wire.json'):
                slot=f.parent
                retry+=len(list(slot.glob('retry_*.json')))
                if (slot/'error.json').exists():
                    assert read(slot/'error.json')['status']==402
                    denied+=1
                if not (slot/'upstream.json').exists():continue
                api=read(slot/'upstream.json');request=read(slot/'request.json');m=read(slot/'meter.json')
                assert api['id']==read(slot/'response.json')['id']
                assert (api['id'] in ids)==(path/'meter.json').exists()
                fees+=price(request,api,m)[0];tokens+=m['tokens'];replies+=1
            done=(folder/'result.json').exists()
            reviewed=(root/tag/'replay/main'/k/t/'meter.json').exists()
            assert reviewed==(path/'meter.json').exists()
            remaining=0 if done else 3-max(int(a=='reuse'),len(list(folder.glob('generation_*/response.json'))))
            ledger.append(dict(model=tag,repeat=k,task=t,method=a,complete=int(done),reviewed=int(reviewed),responses=replies,retries=retry,unfunded=denied,tokens=tokens,estimated_cny=round(fees,8),max_more_replies=remaining))
assert len(ledger)==169
for m,n in requests.items():
    g=[r for r in ledger if r['model']==m]
    assert n==sum(x['responses']+x['retries']+x['unfunded'] for x in g)
    print(m,len(g),{k:round(sum(x[k] for x in g),6) for k in list(g[0])[4:]})
with (root/'checkpoint402/progress.csv').open('x',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(ledger[0]));writer.writeheader();writer.writerows(ledger)
