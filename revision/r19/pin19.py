from route19 import *
tag='gpt4o';wire=payload(tag,dict(max_tokens=64,messages=[dict(role='user',content='Return only the two uppercase letters OK.')],extra_body={'enable_thinking':False},temperature=.3,seed=42));wire['model']='gpt-4o-2024-08-06'
with client(tag) as c:
    r=c.post(URL[tag]+'/chat/completions',json=wire)
    if r.status_code!=200:print(error(r));sys.exit(1)
    a=r.json();print(a.get('model'),a['choices'][0]['finish_reason'],a['choices'][0]['message']['content']=='OK',a.get('usage'));assert a['model']==wire['model']
    with (ROOT/'gpt4o_pin.json').open('x') as f:json.dump(dict(wire=wire,result=a),f)
