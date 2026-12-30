"""SSE recovery for a silent HTTP transfer only. Store the actual chunks and preserve sampling fields."""
from openai.types.chat import ChatCompletion
from run17 import save,read
import time

def stream(send,folder,req):
    assert req==read(folder/'request.json') and req['model']=='Qwen/Qwen3.8-27B'
    assert not (folder/'response.json').exists()
    wire=dict(req,stream=True,stream_options={'include_usage':True})
    save(folder/'stream_request.json',wire)
    events=[];text=[];end=[];counts=[];started=time.monotonic()
    try:
        with send(**wire,timeout=210) as upstream:
            for obj in upstream:
                event=obj.model_dump(mode='json',exclude_none=True);events.append(event)
                if len(events)==1:print('stream began',folder.name,flush=True)
                if event.get('usage'):counts.append(event['usage'])
                for choice in event.get('choices',[]):
                    assert choice['index']==0 and choice.get('delta',{}).get('role','assistant')=='assistant'
                    if choice.get('finish_reason'):end.append(choice['finish_reason'])
                    text.append(choice.get('delta',{}).get('content') or '')
    finally:
        save(folder/'stream_events.json',dict(events=events,seconds=time.monotonic()-started))
    a=events[0];assert a['id'] and all(e['id']==a['id'] and e['model']==req['model'] for e in events)
    assert len(end)==1 and end[0] in ('stop','length') and counts and ''.join(text).strip()
    assert (end[0]=='stop' or counts[-1]['completion_tokens']==req['max_tokens'])
    return ChatCompletion.model_validate(dict(id=a['id'],created=a['created'],model=a['model'],object='chat.completion',usage=counts[-1],choices=[dict(index=0,finish_reason=end[0],message=dict(role='assistant',content=''.join(text)))]))
