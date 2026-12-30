"""Run the frozen scorer and catalog only on pairs with no surviving original candidate."""
import csv
import shutil
from statistics import mean
from interfaces import ROOT, OUT, b, read, save, CASES, r3_paired, r2_common, write, sys, sqlite3, recover_plan
from run19 import r6_run, revised_catalog, design
from plan12 import choose
from component50 import covered

b.install()
root = OUT/'revised20'/sys.argv[1]
root.mkdir()
revised_catalog.ROOT = root
shutil.copytree(b.ROOT/'scratch_db', root/'scratch_db')
cat = r6_run.Catalog()
planner = r3_paired.CircuitPlannerFinal.__new__(r3_paired.CircuitPlannerFinal)
planner.prm_model = r2_common.encoder()
planner.usage_records = []
original = OUT/'revised20/fixed'
db = sqlite3.connect((ROOT/'combined/replay.sqlite').as_uri()+'?mode=ro', uri=True)
db.row_factory = sqlite3.Row
result = []
with (original/'pairs.csv').open(encoding='utf-8-sig') as file:
    for row in csv.DictReader(file):
        if not int(row['fallback']):
            continue
        key = row['trial_id']
        tr = db.execute('select * from trials where trial_id=?', (key,)).fetchone()
        task = tr['t']
        folder = OUT/tr['evidence']
        pair = read(folder/'candidates.json')
        assert pair['selected'] is None and not tr['generation']
        pool = []
        for f in sorted((original/key).glob('candidate_*.json')):
            i = int(f.stem.split('_')[-1])
            saved = read(f)
            response = read(folder/f'planning_{i+2}/response.json')
            assert response['id'] == saved['response_id']
            cleaned = planner._clean_and_repair_json(response['choices'][0]['message']['content'].strip())
            obj = r3_paired.parse(cleaned)
            plan, indices = recover_plan(obj)
            assert plan == saved['plan'] and indices == saved['fields']
            for j in indices:
                c = obj['components'][j]
                c['parameters'] = {'raw_description': c['parameters']}
            score = r3_paired.score_candidate(planner, pair['summary'], dict(data=obj, cleaned=cleaned))
            pool.append(dict(index=i, score=score, plan=plan))
        best, report = choose(pool, cat, CASES[task]['user_requirement'])
        lib = cat.parts(best['plan'])
        hits = [v for v in lib.values() if v]
        binding = r6_run.bindings_for(best['plan']['components'], lib)
        ok = [bool(covered(g,hits)) for g in design[task]['gold']]
        out = root/key
        out.mkdir(parents=True)
        save(out/'catalog.json',dict(selected=best['index'], decision=report, retrieved=lib, bindings=binding, covered=ok))
        result.append(dict(trial_id=key, model=tr['model'], k=tr['k'], selected=best['index'], queries=len(lib), hits=len(hits),
                           all_found=int(len(hits)==len(lib)), recall=mean(ok)))
db.close()
write(root/'lookup.csv',result)
print('COMPLETE',len(result))
