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
with (root/'responses_probe.json').open('x') as f:
    info=dict(request=params,verified=False,attempts=1);st=time.monotonic()
    try:
        with urllib.request.build_opener(Direct()).open(req,timeout=75) as r:body=r.read().decode()
        result=completed_response(body.replace('\r\n','\n'));usage=result.get('usage') or {}
        info.update(id=result.get('id'),model=result.get('model'),usage=usage,finish=result.get('status'),content_ok=output_text(result).strip()=='OK')
        info['verified']=bool(info['content_ok'] and info['model']==params['model'] and usage and usage['input_tokens']>0 and usage['output_tokens']>0 and usage['total_tokens']==usage['input_tokens']+usage['output_tokens'])
    except Exception as e:
        info.update(error=type(e).__name__,status=getattr(e,'code',None))
        if isinstance(e,urllib.error.HTTPError):
            msg=e.read().decode(errors='ignore').lower(); info['hints']=[x for x in ['reasoning','effort','minimal','max_output_tokens','model','quota','not found','unsupported','invalid','not available'] if x in msg]
    info.update(seconds=round(time.monotonic()-st,3));json.dump(info,f,indent=2);print(info)
