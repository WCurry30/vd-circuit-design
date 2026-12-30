"""R21 only. Reconcile transport attempts and active, deduplicated response IDs."""
import csv,sqlite3,sys,json
from pathlib import Path
from collections import Counter
root=Path('experiment_results/todaes/revised21').resolve()
base=root/sys.argv[1]
read=lambda f:json.loads(f.read_bytes())
conn=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
expected={x[0] for x in conn.execute("select response_id from raw where batch='revised21'")}
found=set()
summary=[]
usage=Counter(x.split()[0] for x in (root/'requests.log').read_text().splitlines())
assert sum(usage.values())<=404
for tag in read(root/'scope.json')['jobs']:
    h=root/tag
    retry=slots=successful=streamed=0
    for d in [h/'live',*h.glob('interrupted_*')]:
        for f in sorted(d.glob('main/*/*/*/*/wire.json')):
            folder=f.parent
            slots+=1
            assert folder.name.startswith('generation_')
            retry+=len(list(folder.glob('retry_*.json')))+int((folder/'error.json').exists())
            u=folder/'upstream.json'
            if not u.exists():continue
            a=read(u);rid=a['id']
            assert rid not in found and rid in expected
            found.add(rid);successful+=1
            stream=sorted(folder.glob('events_*.jsonl'))
            if not stream:continue
            streamed+=1
            with stream[-1].open() as s:
                assert json.loads(next(s))['request']==dict(read(f),stream=True,stream_options={'include_usage':True})
                pieces=[];end=[];meter=None
                for line in s:
                    event=json.loads(line);assert event['id']==rid and event['model']==a['model']
                    if event.get('usage'):meter=event['usage']
                    for z in event.get('choices',[]):
                        pieces.append((z.get('delta') or {}).get('content') or '')
                        if z.get('finish_reason'):end.append(z['finish_reason'])
                v=a['choices'][0]
                assert ''.join(pieces)==v['message']['content'] and end==[v['finish_reason']] and meter==a['usage']
    assert usage[tag]==successful+retry,(tag,usage[tag],successful,retry)
    count,tokens,cny=conn.execute("select count(*),sum(tokens),sum(cny) from trace where batch='revised21' and model=?",(tag,)).fetchone()
    assert count==successful
    summary.append(dict(model=tag,attempts=usage[tag],responses=successful,retries=retry,streamed=streamed,tokens=tokens,estimated_cny=cny))
assert expected==found
with (base/'increment.csv').open('x',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
print('COMPLETE',len(found),'replies',sum(usage.values()),'attempts')
