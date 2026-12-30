"""Dry run through local skill proxy with a stub key and a mock outbound transport; no external I/O."""
from pathlib import Path
import sys,threading,json,io,http.client,importlib.util
from unittest.mock import patch

def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
skill=module(Path('experiment_results/todaes/server36/revised17/provider_review/before/scripts/codex_responses_proxy.py'),'skill')
old=module(Path('gpt55-codex-v1-work/provider_adapter/codex_responses_proxy.py'),'old')
root=Path('experiment_results/todaes/server36/revised17')
request=json.loads((root/'route_probe.json').read_text())['request']; payload=json.loads((root/'responses_format_probe.json').read_text())['request']
assert skill.responses_payload(request)==old.responses_payload(request)==payload
assert old.USER_AGENT==skill.DEFAULT_USER_AGENT
url='https://www.sheapi.cc/v1';proof={}
def mock(req,**kw):
    assert req.full_url==url+'/responses' and req.get_method()=='POST' and json.loads(req.data)==payload
    actual={k.lower():v for k,v in req.header_items()};assert set(actual)=={k.lower() for k in old.client_headers('mock')}
    assert actual['user-agent']==old.USER_AGENT and actual['originator']=='Codex Desktop'
    proof.update(mock_only=True,method=req.get_method(),path='/v1/responses',same_payload=True,same_header_names=True,same_client=True)
    return io.BytesIO(b'data: {"type":"response.failed","response":{"error":{"type":"model_not_found"}}}\n\n')
with patch.object(skill.urllib.request,'urlopen',mock):
    with skill.Proxy(('127.0.0.1',0),dict(URL=url.removesuffix('/v1'),KEY='mock',MODEL=request['model']),None,'local',skill.DEFAULT_USER_AGENT) as server:
        thread=threading.Thread(target=server.handle_request,daemon=True);thread.start()
        conn=http.client.HTTPConnection(*server.server_address,timeout=5);conn.request('POST','/probe/v1/chat/completions',json.dumps(request),{'Authorization':'Bearer local'})
        result=conn.getresponse();assert result.status==502 and 'model_not_found' in result.read().decode();conn.close();thread.join(5)
assert proof['same_payload'];print(proof)
with (root/'transport_parity.json').open('x') as f:json.dump(proof,f,indent=2)
