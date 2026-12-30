from route19 import ROOT,json,Path,MODELS
import sqlite3
read=lambda p:json.loads(p.read_text());p=read(ROOT/'aligned.json');p['jobs']['gpt55']=read(ROOT/'protocol.json')['jobs']['gpt55']
con=sqlite3.connect((ROOT.parent/'revised18/index.sqlite').as_uri()+'?mode=ro',uri=True)
old=set(con.execute('select cast(k as text),t,arm from trials where model="gpt55"'));con.close()
active={(k,t,a) for k,t,arms in p['jobs']['gpt55'] for a in arms}
live=ROOT/'gpt55/live';done={f.parts[-4:-1] for f in live.glob('*/*/*/*/result.json')}
assert len(done)==92 and len(active)==380 and len(old)==40 and done<=active and active.isdisjoint(old)
assert len(list(live.glob('*/*/*/*/*/response.json')))==227
for f in live.glob('*/*/*/*/*/response.json'):
 assert read(f)['model']==p['snapshot']['gpt55'] and (f.parent/'meter.json').is_file()
p['notes']='Use the 40 pre-existing AIGCBest 04-24 trials once. All new GPT-5.5 responses use Packy 04-23. Report source by slot, and compare separately on common subsets. Other arms unchanged. Supersedes aligned.json before starting the second repeat.'
p['prior_gpt55']=dict(version='gpt-5.5-2026-04-24',route='https://api2.aigcbest.top/v1',slots=sorted(old))
with (ROOT/'resumed.json').open('x') as f:json.dump(p,f,indent=2)
print(len(old),len(done),len(active-done))
