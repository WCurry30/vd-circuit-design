from route19 import *
with client('gpt55') as c:
    for base in ['https://cf.api.fan','https://slb-v1.api.fan']:
        r=c.get(base+'/v1/models',timeout=15);print(base,r.status_code)
        if r.status_code==200:
            a=r.json().get('data',[]);print(len(a),[x.get('id') for x in a if any(k in x.get('id','') for k in ('5.5','gpt-5'))][:35])
        r=httpx.get(base+'/api/pricing',timeout=15);print('pricing',r.status_code)
        if r.status_code==200 and 'json' in r.headers.get('content-type',''):
            a=r.json().get('data',[]);print([{k:x[k] for k in x if k in ('model_name','supported_endpoint_types','enable_groups')} for x in a if isinstance(x,dict) and x.get('model_name')=='gpt-5.5'][:2])
