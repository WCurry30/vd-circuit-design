"""List each unsuccessful R21 transport attempt including requests that later succeeded after resume."""
from pathlib import Path
from collections import Counter
import json,csv,sqlite3,sys
root=Path('experiment_results/todaes/revised21').resolve()
base=root/'combined'
read=lambda p:json.loads(p.read_bytes())
con=sqlite3.connect((base/'replay.sqlite').as_uri()+'?mode=ro',uri=True)
q=con.execute
failures=[]
observed=Counter()
for tag in read(root/'scope.json')['jobs']:
    for folder in [root/tag/'live',*(root/tag).glob('interrupted_*')]:
        for f in folder.glob('main/*/*/*/*/wire.json'):
            k,t,arm,slot=f.parent.parts[-4:]
            trial=f'dev/{tag}/{k}/{t}/{arm}'
            row=q('select response_id,wire from trace where trial_id=? and slot=?',(trial,slot)).fetchone()
            assert row and read(f)==json.loads(row[1]),f
            if (f.parent/'upstream.json').is_file():
                assert row[0]==read(f.parent/'upstream.json')['id']
                observed[tag]+=1
            for error in sorted([*f.parent.glob('retry_*.json'),*f.parent.glob('error.json')]):
                observed[tag]+=1
                e=read(error)
                failures.append(dict(model=tag,trial_id=trial,slot=slot,source=str(error.relative_to(root)),status=e.get('status'),cause=e.get('error') or ','.join(e.get('matched',[])),later_response=row[0]))
assert observed==Counter(x.split()[0] for x in (root/'requests.log').read_text().splitlines())
assert len(failures)+q("select count(*) from raw where batch='revised21'").fetchone()[0]==sum(observed.values())<=404
with (root/'analog/transport.csv').open('x',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(failures[0]));w.writeheader();w.writerows(failures)
print('Verified',observed,len(failures),'transport failures',Counter((f['status'],f['cause']) for f in failures))
