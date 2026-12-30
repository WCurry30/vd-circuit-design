"""Prepare blinded plan-choice inputs and replayable AnalogCoder feedback, without model calls."""
import json,random,re
from archive import FINAL,OUT,read,trials,write


def feedback_message(evaluation):
    assert not evaluation['passed']
    body={k:evaluation.get(k) for k in ('failure_stage','metric','measured','target','tolerance','detail')}
    # Preserve diagnostics but not absolute host paths or per-trial routing.
    text=re.sub(r'/(?:home|Users|tmp|private)/[^\s"\\]+','[artifact]',json.dumps(body,ensure_ascii=False))
    return {'role':'user','content':('The shared circuit evaluation failed. Use the following measurements and diagnostics to correct the design. '
            'Preserve the specified interface, fixed models, and requested topology. Return the complete corrected PySpice program in one Python code block.\n'+text)}


def main():
    root=FINAL.parent/'component_studies/component_planning_50'
    tasks={x['id']:x['user_requirement'] for x in read(root/'statistics/tasks.json')}
    paths=list((root/'raw_batches').glob('*/results/*/*/full/record.json'))+list((FINAL/'component_records').glob('*/*/*/full/record.json'))
    choices=OUT/'inputs/plan_choice';choices.mkdir(exist_ok=True,parents=True)
    rng=random.Random(24031);index=[]
    for f in sorted(paths):
        x=read(f);m,t=x['model'],x['task'];obj=read(f.parent/'candidates.json')
        valid=[v for v in obj['candidates'] if v['data']];rng.shuffle(valid)
        mapping={chr(65+i):c['index'] for i,c in enumerate(valid)}
        request=[{'role':'system','content':'Choose the component plan that best satisfies the original requirement. The summary is advisory. Return only the letter of one available option.'},
                 {'role':'user','content':json.dumps(dict(requirement=tasks[t],summary=obj['summary'],options={k:v['data'] for k,v in zip(mapping,valid)}),ensure_ascii=False)}]
        file=choices/f'{m}_{t}.json';file.write_text(json.dumps(request,ensure_ascii=False,indent=2))
        assert not any(field in file.read_text() for field in ('golden_components','component_recall','selected_index','"matched"'))
        index.append(dict(model=m,task=t,available=len(valid),map=json.dumps(mapping),full=x['selected_index'],first=0))
    assert len(index)==300 and sum(x['available'] for x in index)==899
    write('choice_index.csv',index)
    feedback=OUT/'inputs/analog_feedback';feedback.mkdir(exist_ok=True,parents=True)
    rows=[]
    for (m,t,r,a),f,j,end in trials():
        if a!='analogcoder' or j['passed'] or not end.get('evaluation') or j['generation_calls']>=3:continue
        n=end['attempt'];src=f/f'attempt_{n}'
        answer=(src/'response.txt').read_text()
        messages=read(src/'prompt.json')+[{'role':'assistant','content':answer},feedback_message(end['evaluation'])]
        assert messages[-2]['content'] and not re.search(r'/(home|Users)/',messages[-1]['content'])
        (feedback/f'{m}_{t}_{r}.json').write_text(json.dumps(messages,ensure_ascii=False,indent=2))
        rows.append(dict(model=m,task=t,repeat=r,prior_calls=j['generation_calls'],remaining=3-j['generation_calls'],stage=end['evaluation']['failure_stage']))
    assert len(rows)==190
    write('feedback_index.csv',rows)
    print(len(index),'plan inputs,',len(rows),'archived feedback inputs; model calls 0')

if __name__=='__main__':main()
