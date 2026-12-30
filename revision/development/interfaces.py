"""Production plan and optional context-argument normalization."""
import copy, json
from r4_paired import parse, CELLS
import r3_paired, r4_paired, r6_run, r2_common
from r2_common import read,save
from plan12 import choose
previous_plan = r6_run.plan_full
previous_export = r4_paired.export

def validate(obj):
    plan = r3_paired.normalize_plan(obj)
    if len(plan['components']) > 64 or not all(isinstance(c['search_query'], str) for c in plan['components']):
        raise ValueError('invalid BOM')
    return plan


def recover_plan(data):
    edited = copy.deepcopy(data)
    touched = []
    for i, item in enumerate(edited['components']):
        if isinstance(item, dict):
            value = item.get('parameters')
            if isinstance(value, str) and value.strip():
                item['parameters'] = {'raw_description': value}
                touched.append(i)
    if not touched:
        raise ValueError('no unambiguous text field')
    result = validate(edited)
    for i in touched:
        edited['components'][i]['parameters'] = edited['components'][i]['parameters']['raw_description']
    assert edited == data
    return result, touched


def adapt_calls(data, selected):
    edits = []
    obj = copy.deepcopy(data)
    for i, call in enumerate(obj['instances']):
        name, args = call['name'], call['args']
        if name not in selected or name not in CELLS or not isinstance(args, list):
            continue
        expected = 6 if name == 'parallel_rc' else 7
        if len(args) == expected + 1 and args[0] == 'circuit':
            edits.append(i)
            del args[0]
    restored = copy.deepcopy(obj)
    for i in edits:
        restored['instances'][i]['args'].insert(0, 'circuit')
    assert restored == data
    return obj, edits


def adapt_pair(folder, req, catalog):
    pair = read(folder/'candidates.json')
    assert pair['selected'] is None and len(pair['candidates'])==2
    planner = r3_paired.CircuitPlannerFinal.__new__(r3_paired.CircuitPlannerFinal)
    planner.prm_model = r2_common.encoder()
    planner.usage_records = []
    pool = []
    for i in range(2):
        a = read(folder/f'planning_{i+2}/response.json')['choices'][0]
        if a['finish_reason'] != 'stop':
            continue
        try:
            clean = planner._clean_and_repair_json(a['message']['content'].strip())
            obj = r3_paired.parse(clean)
            try:
                r3_paired.normalize_plan(obj)
            except ValueError as err:
                if str(err) != 'component parameters must be an object':
                    raise
            else:
                continue
            plan, indices = recover_plan(obj)
        except (KeyError,ValueError,TypeError):
            continue
        for j in indices:
            c = obj['components'][j]
            c['parameters'] = {'raw_description':c['parameters']}
        score = r3_paired.score_candidate(planner,pair['summary'],dict(data=obj,cleaned=clean))
        pool.append(dict(index=i,score=score,plan=plan,fields=indices))
    best, report = choose(pool,catalog,req)
    if not best:
        return None,None
    save(folder/'fallback.json',dict(candidates=pool,selected=best['index'],decision=report))
    plan = best['plan']
    plan['elaborated_requirement']='Original user requirement:\n'+req+'\n\nPlanner elaboration:\n'+pair['summary']
    return plan,catalog.parts(plan)


def plan_full(meter, task, req, seed, folder, catalog):
    result = previous_plan(meter,task,req,seed,folder,catalog)
    if not result[0]:
        return adapt_pair(folder,req,catalog)
    return result


def export(answer,selected,work):
    try:
        return previous_export(answer,selected,work)
    except ValueError as err:
        if str(err) != 'Use an available helper with its exact argument count after circuit':
            raise
        fixed, edits = adapt_calls(parse(answer),selected)
        if not edits:
            raise
        save(work/'adapter_delta.json',dict(removed=edits,selected=selected))
    return previous_export(json.dumps(fixed),selected,work)


