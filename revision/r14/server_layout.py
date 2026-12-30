"""Build a read-only-by-convention view over the original server batches without modifying them."""
import csv
import json
from pathlib import Path

root=Path(__file__).resolve().parents[2]
base=root/'legacy-source'
final=root/'experiment_results/final'
comp=final.parent/'component_studies/component_planning_50'
additional={'gpt55':'gpt55-codex-v1-work','qwen38':'qwen38-thinking-v2-work'}


def link(source,target):
    assert source.exists(),source
    target.parent.mkdir(exist_ok=True,parents=True)
    if not target.is_symlink():target.symlink_to(source)
    assert target.resolve()==source.resolve()


for name in ('development','benchmark'):
    link(base/'routing-fix-v1-work'/name,root/'revision'/name)
link(base/'component49-v1-work/component50.py',root/'experiments/scripts/component50.py')
tasks=[]
for name in ('component49','component50-extra'):
    src=base/(name+'-v1-work')
    tasks.extend(json.loads((src/'tasks.json').read_text()))
    dest=comp/'raw_batches'/src.name/'results'
    for m in ['v4','v32','gpt4o','qwen36']:
        link(src/'results'/m,dest/m)
    for m,folder in additional.items():
        link(base/folder/name/'results'/m,final/'component_records'/m/name)
assert len(tasks)==50
(comp/'statistics').mkdir(exist_ok=True,parents=True)
(comp/'statistics/tasks.json').write_text(json.dumps(tasks))
rows=[]
for m in ('v4','v32','gpt4o','qwen36','gpt55','qwen38'):
    for arm in ['full','analogcoder','spicepilot','direct']+(['equal_call','no_grounding','no_cleanup','no_preparation','no_family_prompts'] if m=='v4' else []):
        if m in additional: folder=additional[m]+'/results/main'
        elif arm not in ('analogcoder','spicepilot','direct'):folder=('routing-fix-v1' if m=='v4' else 'routing-fix-transfer-v1')+'-work/results'
        else:folder=('formal-v1-v4flash' if m=='v4' else 'formal-v1')+'-work/results'
        files=sorted((base/folder/'units'/m).glob('eda_*/*/'+arm+'/record.json'))
        assert len(files)==60,(m,arm,len(files))
        for f in files:
            t,r=f.parts[-4:-2]
            dest=final/'records/units'/m/t/r
            link(f.parent,dest/arm)
            if arm=='full':link(f.parent.parent/'preparation.json',dest/'preparation.json')
            j=json.loads(f.read_text())
            rows.append(dict(model=m,task=t,repeat=r,arm=arm,passed=j['passed'],generation_calls=j['generation_calls'],record=str((dest/arm/'record.json').relative_to(final))))
with (final/'trial_index.csv').open('w') as out:
    writer=csv.DictWriter(out,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
print(len(rows),sum(x['passed'] for x in rows),sum(x['generation_calls'] for x in rows))
with (root/'submission_index.csv').open() as file:
    index={(x['model'],x['task'],x['repeat'],x['arm']):x for x in csv.DictReader(file)}
for row in rows:
    k=tuple(row[col] for col in ('model','task','repeat','arm'))
    original=index.pop(k)
    record=json.loads((final/row['record']).read_text())
    assert str(record['selected_attempt'] or '')==original['selected_attempt'],k
    assert all(str(record[col])==original[col] for col in ('passed','generation_calls')),k
assert not index
