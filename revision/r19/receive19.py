"""Preserve SF streaming events, never splice responses between attempts."""
import json
from pathlib import Path

def receive(c,url,wire,folder,i):
    params=dict(wire,stream=True,stream_options={'include_usage':True})
    events=[];text=[];reasons=[];usage=[];finish=[]
    with (folder/f'events_{i}.jsonl').open('x') as out:
        print(json.dumps({'request':params},ensure_ascii=False),file=out)
        with c.stream('POST',url,json=params,timeout=300) as r:
            if r.status_code!=200:
                r.read();return r,None
            for line in r.iter_lines():
                if not line.startswith('data:'):continue
                data=line[5:].strip()
                if data=='[DONE]':break
                if not data:continue
                event=json.loads(data);events.append(event);print(data,file=out,flush=True)
                if event.get('usage'):usage.append(event['usage'])
                for delta in event.get('choices',[]):
                    assert delta['index']==0
                    text.append((delta.get('delta') or {}).get('content') or '')
                    reasons.append((delta.get('delta') or {}).get('reasoning_content') or '')
                    if delta.get('finish_reason'):finish.append(delta['finish_reason'])
    if not events or not usage or not finish:return r,None
    ref=events[0];assert all(e.get('id')==ref['id'] and e.get('model')==ref['model'] for e in events)
    assert len(finish)==1 and not any(reasons)
    result=dict(id=ref['id'],created=ref['created'],model=ref['model'],object='chat.completion',usage=usage[-1],choices=[dict(index=0,finish_reason=finish[0],message=dict(role='assistant',content=''.join(text)))])
    return r,result
