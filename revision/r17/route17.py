"""Run only once by explicit request. No experiment prompts or task data."""
from pathlib import Path
import sys,time,json
from openai import OpenAI
sys.path.insert(0,'revision/r14/development')
from alignment_config import provider_blocks
p=provider_blocks(Path('../.env'))['gpt-5.5']
assert p['URL'].rstrip('/')=='https://www.sheapi.cc/v1' and p['MODEL']=='gpt-5.5'
root=Path('experiment_results/todaes/revised17')
client=OpenAI(base_url=p['URL'],api_key=p['KEY'],timeout=75,max_retries=0)
params=dict(model=p['MODEL'],max_completion_tokens=64,messages=[dict(role='user',content='Return only the two uppercase letters OK.')])
with (root/'route_probe.json').open('x') as f:
    info=dict(request=params,verified=False,attempts=1)
    st=time.monotonic()
    try:
        r=client.chat.completions.create(**params)
        info.update(id=r.id,model=r.model,usage=r.usage.model_dump() if r.usage else None,finish=r.choices[0].finish_reason,content_ok=(r.choices[0].message.content or '').strip()=='OK')
        info['verified']=bool(info['content_ok'] and r.model==params['model'] and r.usage and r.usage.prompt_tokens>0 and r.usage.completion_tokens>0 and r.usage.total_tokens==r.usage.prompt_tokens+r.usage.completion_tokens)
    except Exception as e:
        info.update(error=type(e).__name__,status=getattr(e,'status_code',None))
    info.update(seconds=round(time.monotonic()-st,3));json.dump(info,f,indent=2);print(info)
