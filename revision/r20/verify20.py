"""Validate the local copy against the original trials, including the response IDs."""
from pathlib import Path
from collections import Counter
import csv, json, sqlite3, sys

base = Path(sys.argv[1]).resolve()
root = base/'check'
conn = sqlite3.connect((base.parent/'revised19/combined/replay.sqlite').as_uri()+'?mode=ro', uri=True)

def rows(name):
    with (root/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def load(path):
    return json.loads(path.read_bytes())

refs = {(t,s):r for t,s,r in conn.execute('select trial_id,slot,response_id from calls')}
plans = rows('fixed/candidates.csv')
assert len(plans)==720 and len({(x['trial_id'],x['candidate']) for x in plans})==720
for x in plans:
    assert refs[x['trial_id'],'planning_'+str(2+int(x['candidate']))]==x['response_id']
    assert int(x['original'])+int(x['recovered'])<=1
missing = {t for t, in conn.execute("select trial_id from trials where arm='full' and generation=0")}
assert missing=={t.rsplit('/',1)[0]+'/full' for t, in conn.execute("select trial_id from trials where arm='equal_call' and generation=0")}
found = rows('lookup/lookup.csv')
assert len(found)==len(missing) and {x['trial_id'] for x in found}==missing
for x in found:
    key = x['trial_id']
    lib = load(root/'lookup'/key/'catalog.json')
    plan = load(root/'fixed'/key/('candidate_'+x['selected']+'.json'))
    assert {c['uid'] for c in plan['plan']['components']}==set(lib['retrieved'])
    assert sum(map(bool,lib['retrieved'].values()))==int(x['hits'])
    assert abs(sum(lib['covered'])/len(lib['covered'])-float(x['recall']))<1e-10
calls = rows('fixed/reuse.csv')
for pos in ['first','last']:
    group = [r for r in calls if int(r[pos])]
    assert len(group)==len({r['trial_id'] for r in group})==360
for x in calls:
    if not int(x['edits']):
        continue
    d = root/'fixed'/x['trial_id']/('attempt_'+x['attempt'])
    patch = load(d/'edit.json')
    assert patch['response_id']==x['response_id']==refs[x['trial_id'],'generation_'+x['attempt']]
    assert len(patch['removed'])==int(x['edits']) and not int(x['original'])
    if int(x['deck']):
        assert load(d/'equivalent.json')['same'] and int(load(d/'score.json')['passed'])==int(x['passed'])
    else:
        assert not int(x['passed']) and not (d/'score.json').exists()
# A conservative ceiling. A changed failure can alter only the remaining feedback turns.
possible = list(conn.execute("""select model,trial_id,min(n) from trials join attempts using(trial_id)
        where arm='reuse' and detail like '%exact argument count after circuit%' group by model,trial_id"""))
print('Conservative cap for changed reuse replies',sum(3-n for _,_,n in possible),Counter((m,n) for m,_,n in possible))
print('Validated',len(plans),'candidates,',len(found),'lookups,',sum(int(x['edits'])>0 for x in calls),'adapter edits')
conn.close()
