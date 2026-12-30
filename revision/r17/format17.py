from pathlib import Path
import sys,time,json,urllib.request,urllib.error
from codex_responses_proxy import responses_payload,completed_response,output_text,client_headers,DEFAULT_USER_AGENT
sys.path.insert(0,'revision/r14/development')
from alignment_config import provider_blocks
p=provider_blocks(Path('../.env'))['gpt-5.5']
assert p['URL'].rstrip('/')=='https://www.sheapi.cc/v1' and p['MODEL']=='gpt-5.5'
root=Path('experiment_results/todaes/revised17')
prev=json.loads((root/'route_probe.json').read_text());assert prev['status']==404
params=responses_payload(prev['request'])
req=urllib.request.Request(p['URL'].rstrip('/')+'/responses',data=json.dumps(params).encode(),headers=client_headers(p['KEY'],DEFAULT_USER_AGENT))
class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):return None
with (root/'responses_format_probe.json').open('x') as f:
    info=dict(request=params,verified=False,attempts=1);st=time.monotonic()
    try:
        with urllib.request.build_opener(Direct()).open(req,timeout=75) as r:body=r.read().decode()
        events=[]
        for line in body.splitlines():
            if line.startswith('data:'):
                try:events.append(json.loads(line[5:].strip()))
                except ValueError:pass
        if not events:
            try:events=[json.loads(body)]
            except ValueError:pass
        import re
        info['stream']=[e.get('type','no_type') for e in events if isinstance(e,dict) and re.fullmatch('[a-z_.]+',str(e.get('type','no_type')))][:40]
        info['bytes']=len(body)
        info['hints']=[x for x in ['reasoning.effort','minimal','max_output_tokens','not supported','quota','forbidden','unsupported','access denied','invalid','incomplete','blocked','rate limit','exceeded','insufficient','余额','用量'] if x in body.lower()]
        results=[e['response'] for e in events if e.get('type')=='response.completed']
        if not results:
            for e in events:
                sub=e.get('response') or e
                if sub.get('usage'):info['usage']=sub['usage']
                if sub.get('model'):info['model']=sub['model']
                err=sub.get('error') or {}
                if isinstance(err,dict):
                    for key in ('code','type','param'):
                        val=err.get(key)
                        if isinstance(val,str) and re.fullmatch('[a-z_.]{1,55}',val):info['error_'+key]=val
            raise RuntimeError()
        result=results[-1];usage=result.get('usage') or {}
        info.update(id=result.get('id'),model=result.get('model'),usage=usage,finish=result.get('status'),content_ok=output_text(result).strip()=='OK')
        info['verified']=bool(info['content_ok'] and info['model']==params['model'] and usage and usage['input_tokens']>0 and usage['output_tokens']>0 and usage['total_tokens']==usage['input_tokens']+usage['output_tokens'])
    except Exception as e:
        info.update(error=type(e).__name__,status=getattr(e,'code',None))
        if isinstance(e,urllib.error.HTTPError):
            msg=e.read().decode(errors='ignore').lower(); info['hints']=[x for x in ['reasoning','effort','minimal','max_output_tokens','model','quota','not found','unsupported','invalid','not available'] if x in msg]
    info.update(seconds=round(time.monotonic()-st,3));json.dump(info,f,indent=2);print(info)
