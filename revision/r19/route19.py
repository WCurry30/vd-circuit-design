from pathlib import Path
import json,sys,time,httpx
sys.path.insert(0,'revision/r14/development')
from alignment_config import provider_blocks
sys.path.pop(0)
ROOT=Path('experiment_results/todaes/revised19').resolve()
SF='https://api.siliconflow.cn/v1'
MODELS={'v32':'Pro/deepseek-ai/DeepSeek-V3.2','qwen38':'Qwen/Qwen3.8-27B','qwen36':'Qwen/Qwen3.6-35B-A3B','gpt4o':'gpt-4o','gpt55':'gpt-5.5'}
URL={t:{'gpt4o':'https://api2.aigcbest.top/v1','gpt55':'https://www.packyapi.com/v1'}.get(t,SF) for t in MODELS}
CONFIG=dict(URL)
URL['gpt55']='https://cf.api.fan/v1'
def client(tag):
    model=MODELS[tag]; p=provider_blocks(Path(os.environ.get('EDA_ENV_FILE', '../.env')))[model]
    assert p['URL'].rstrip('/') in (URL[tag],URL[tag].removesuffix("/v1")) and p['MODEL']==model and p['KEY']
    return httpx.Client(headers={'Authorization':'Bearer '+p['KEY']},follow_redirects=False,timeout=300)
def payload(tag,kw):
    d=dict(kw,model=MODELS[tag]); extra=d.pop('extra_body')
    if tag=='gpt55':d.update(reasoning_effort='none',max_completion_tokens=d.pop('max_tokens'))
    elif URL[tag]==SF:d.update(extra)
    return d
def error(r):
    text=r.text.lower();return dict(status=r.status_code,matched=[x for x in ['quota','balance','余额','额度','无可用渠道','分组','insufficient','model_not_found','unsupported','not supported','max_tokens','max_completion_tokens','temperature','reasoning_effort','seed','parameter','timeout','responses','permission','unauthorized','rate limit','bad gateway','stream','overloaded','sensitive'] if x in text])
def probe(tag):
    path=ROOT/(tag+'_probe.json');assert not path.exists()
    wire=payload(tag,dict(max_tokens=64,messages=[dict(role='user',content='Return only the two uppercase letters OK.')],extra_body={'enable_thinking':False},temperature=.3,seed=42))
    st=time.monotonic();info=dict(url=URL[tag],wire=wire)
    with client(tag) as c:
        r=c.post(URL[tag]+'/chat/completions',json=wire)
        if r.status_code==200 and 'json' in r.headers.get('content-type','') and r.json().get('choices'):
            a=r.json();info.update(result=a);print(tag,a.get('model'),a['choices'][0]['finish_reason'],a['choices'][0]['message']['content']=='OK',a.get('usage'))
        else:info.update(error=error(r));print(tag,info['error'])
    info['seconds']=time.monotonic()-st
    with path.open('x') as f:json.dump(info,f)
if __name__=='__main__':
    for tag in sys.argv[1:]:probe(tag)
