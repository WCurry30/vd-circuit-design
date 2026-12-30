"""Account-level delta only. Output no credentials, no request text."""
from route19 import ROOT,URL,client,json,time,sys
from collections import Counter,defaultdict
usage=defaultdict(Counter);seen=set()
for tag in ('gpt4o','gpt55'):
    for d in [ROOT/tag/'live',*(ROOT/tag).glob('interrupted_*')]:
        for f in d.glob('*/*/*/*/*/upstream.json'):
            x=json.loads(f.read_text());u=x['usage'];assert x['id'] not in seen;seen.add(x['id']);usage[x['model']].update(dict(calls=1,i=u['prompt_tokens'],o=u['completion_tokens'],cached=(u.get('prompt_tokens_details') or {}).get('cached_tokens',0) or 0))
with client('gpt4o') as c:
    r=c.get(URL['gpt4o'][:-3]+'/dashboard/billing/usage',timeout=15);r.raise_for_status();value=float(r.json()['total_usage'])
a=dict(usage=usage,time=int(time.time()),account=value,delta_since_r18=value-float((ROOT.parent/'revised18/end.json').read_text()))
print(json.dumps(a));
with (ROOT/('usage_'+str(a['time'])+'.json')).open('x') as f:json.dump(a,f,indent=2)
