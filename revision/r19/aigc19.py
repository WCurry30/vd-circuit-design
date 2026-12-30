"""Freeze the pre-switch provider by individual response, not by trial outcome."""
from route19 import ROOT,json
read=lambda f:json.loads(f.read_text())
h=ROOT/'gpt55';d=h/'live';p=read(ROOT/'resumed.json');assert (h/'STOP').exists()
items={}
for f in d.glob('*/*/*/*/*/response.json'):
    a=read(f);assert a['model']==p['snapshot']['gpt55'] and read(f.parent/'meter.json')['model']==a['model']
    items[str(f.parent.relative_to(d))]=a['id']
assert len(items)==len(set(items.values()))==509
prior=p['prior_gpt55'];assert prior['route']==p['routes']['gpt4o']
with (ROOT/'aigc55.json').open('x') as out:
    json.dump(dict(new_route=prior['route'],expected=prior['version'],previous=p['routes']['gpt55'],previous_version=p['snapshot']['gpt55'],packy=items,completed=len(list(d.glob('*/*/*/*/result.json')))),out,indent=2)
print('Preserved',len(items),'Packy responses')
