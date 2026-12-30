"""Verify the private payment-stop snapshot without running any generated code."""
import tarfile,sqlite3,tempfile,csv,json,re
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone,timedelta
here=Path(__file__).resolve().parent

def rows(f):
    with f.open(encoding='utf-8-sig') as file:return list(csv.DictReader(file))

def obj(p):return json.loads(p.read_text())

def check(root):
    state=obj(root/'billing_stop/checkpoint.json');frozen=obj(root/'protocol.json');prices=frozen['previous']['prices']
    p=root/'billing_stop';db=sqlite3.connect((p/'checkpoint.sqlite').as_uri()+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
    assert db.execute('pragma integrity_check').fetchone()[0]=='ok'
    new=0;amount=0;ids=set();counts=Counter();models=frozen['models']
    for z in db.execute('select * from replies'):
        d=root/Path(*Path(z['path']).parts[1:]);q,y,m=[obj(d/(k+'.json')) for k in ('request','response','meter')]
        assert [q,y,m]==[json.loads(z[k]) for k in ('request','response','meter')]
        assert y['id']==z['response_id'] and y['id'] not in ids;ids.add(y['id'])
        tag=d.relative_to(root).parts[0];counts[tag]+=1
        assert q['model']==z['model']==y['model']==models[tag]==m['model'] and q['seed']==m['seed']
        assert y['usage']['total_tokens']==m['tokens']==z['tokens']==m['input']+m['output']
        off=2<=datetime.fromtimestamp(y['created'],tz=timezone(timedelta(hours=8))).hour<8
        rates={x['componentCode']:float(x['realTimePriceCnyUnit'])/1000 for x in prices if x['playgroundName']==q['model'] and (not x['coordinateDesc'] or off==x['coordinateDesc'].endswith('时段: 2点～8点'))}
        fee=rates['input-tokens']*(m['input']-m['cached'])+rates.get('cached-input-tokens',rates['input-tokens'])*m['cached']+rates['output-tokens']*m['output']
        assert abs(fee-z['cny'])<1e-8;amount+=fee;new+=1
    db.close()
    for tag in models:
        assert counts[tag]==state[tag]['answers'] and len(list((root/tag).rglob('result.json')))==state[tag]['trials']
    assert obj(root/'rewind/verified.json')['answers']==counts['qwen38']
    calls=rows(root/'aux/aux_calls.csv');assert len(calls)==301
    for c in calls:
        d=root/Path(*Path(c['path']).parts[1:]);y=obj(d/'response.json');assert y['id']==c['response_id'] and y['id'] not in ids;ids.add(y['id'])
        if c['fresh']=='1':amount+=float(c['cny']);new+=1
    assert abs(amount-state['metered_cny'])<1e-7
    trials=rows(p/'trials.csv');assert len(trials)==480
    for s in rows(p/'summary.csv'):
        g=[z for z in trials if z['model']==s['model'] and z['arm']==s['arm']];assert len(g)==60
        for k in ('first','raw','effective','filtered','cny','tokens'):assert abs(sum(float(z[k]) for z in g)-float(s[k]))<1e-7
    for z in rows(p/'paired.csv'):
        g={(u['k'],u['t'],u['arm']):int(u['effective']) for u in trials if u['model']==z['model']}
        diff=defaultdict(int)
        for (k,t,a),v in g.items():
            if a=='full':diff[t]+=v-g[k,t,z['other']]
        null=[0]
        for n in diff.values():
            if n:null=[j+d for j in null for d in (n,-n)]
        assert sum(diff.values())==int(z['net']) and sum(abs(x)>=abs(sum(diff.values())) for x in null)/len(null)==float(z['task_swap_p'])
    print('VERIFIED',counts, new, round(amount,8), 'unmetered',state['unmetered_events'])

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve();stage=[]
        with tarfile.open(here/'checkpoint.tar.gz') as arc:
            for member in arc:
                p=Path(member.name);assert member.isfile() and not p.is_absolute() and '..' not in p.parts
                content=arc.extractfile(member).read();assert not re.search(rb'\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}',content)
                f=root/p;f.parent.mkdir(exist_ok=True,parents=True)
                with f.open('xb') as stream:stream.write(content)
                if p.parts[0]=='billing_stop' or str(p)=='rewind/verified.json':stage.append(f)
        check(root)
        for f in stage:
            dest=here/f.name
            if not dest.exists():
                with dest.open('xb') as stream:stream.write(f.read_bytes())
            assert dest.read_bytes()==f.read_bytes()
