"""Reconcile physical responses, streamed usage, quota stops and retries with final trial links."""
from pathlib import Path
from collections import Counter
import csv,sys,sqlite3,json
root=Path('experiment_results/todaes/revised19').resolve();base=root/sys.argv[1];read=lambda f:json.loads(f.read_text())
c=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
expected=set(x[0] for x in c.execute("select response_id from raw where batch='revised19'"));found=set();out=[];totals=[];changes=[]
for tag in read(root/'resumed.json')['models']:
    h=root/tag;counts=Counter()
    for d in [h/'live',*(p for p in h.glob('interrupted_*') if 'replay' not in p.name)]:
        for f in d.glob('*/*/*/*/*/wire.json'):
            src=f.parent;name=str(src.relative_to(root));u=src/'upstream.json';sse=list(sorted(src.glob('events_*.jsonl')));counts['slots']+=1
            for e in sorted(src.glob('retry_*.json'))+list(src.glob('error.json')):
                r=read(e);counts['errors']+=1;out.append(dict(model=tag,source=name,file=e.name,status=r.get('status'),error=r.get('error') or ','.join(r.get('matched',[])),later_answer=int(u.exists())))
            if not u.exists():counts['no_response']+=1;continue
            a=read(u);rid=a['id'];assert rid not in found;found.add(rid)
            if rid not in expected:
                counts['excluded']+=1;out.append(dict(model=tag,source=name,file=u.name,status=200,error='excluded '+a['model'],later_answer=0));continue
            counts['indexed']+=1
            if not sse:continue
            counts['streamed']+=1
            with sse[-1].open() as fh:
                params=json.loads(next(fh))['request']; assert params==dict(read(f),stream=True,stream_options={'include_usage':True})
                text=[];end=[];usage=None
                for line in fh:
                    data=json.loads(line);assert data['id']==rid and data['model']==a['model']
                    if data.get('usage'):usage=data['usage']
                    for z in data.get('choices',[]):
                        text.append((z.get('delta') or {}).get('content') or '')
                        if z.get('finish_reason'):end.append(z['finish_reason'])
                v=a['choices'][0];assert ''.join(text)==v['message']['content'] and end==[v['finish_reason']] and usage==a['usage']
    totals.append(dict(model=tag,**{k:counts[k] for k in ('slots','no_response','excluded','indexed','streamed','errors')}))
    for f in (h/'replay').glob('selection/*/*/lookup_drift.json'):
        changes.append(dict(model=tag,mode=f.parts[-3],task=f.parts[-2],kind='request replay',details=json.dumps(read(f),ensure_ascii=False)))
    for row in read(h/'score/drift.json'):
        changes.append(dict(model=tag,mode=row['mode'],task=row['task'],kind='catalog recheck',details=json.dumps(row,ensure_ascii=False)))
    print('CHECK',tag,dict(counts))
assert not expected-found and len(found-expected)==4
for name,rows in [('transport',out),('transport_summary',totals),('lookup_drift',changes)]:
    if not rows:continue
    with (base/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print('COMPLETE',len(expected),len(changes));c.close()
