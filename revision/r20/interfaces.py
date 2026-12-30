"""Fixed-response sensitivity only. No new model calls, new choices or edited trajectories."""
import collections
import copy
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, 'revision/r19')
from run19 import ROOT, OUT, b, read, save, r2_common, CASES
from boundary19 import install
from r4_paired import parse, CELLS
from r4_adapter import export
from r9_summary import write
import r3_paired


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


def planning(trial, folder, target):
    pair = read(folder / 'candidates.json')
    planner = r3_paired.CircuitPlannerFinal.__new__(r3_paired.CircuitPlannerFinal)
    assert len(pair['candidates']) == 2
    entries = []
    for i, original in enumerate(pair['candidates']):
        response = read(folder / f'planning_{i+2}/response.json')
        a = response['choices'][0]
        row = dict(trial_id=trial['trial_id'], model=trial['model'], candidate=i, response_id=response['id'],
                   original=int('plan' in original), recovered=0, fields=0, error='')
        entries.append(row)
        if row['original']:
            continue
        try:
            obj = r3_paired.parse(planner._clean_and_repair_json(a['message']['content'].strip()))
            try:
                validate(obj)
            except ValueError as err:
                if str(err) != 'component parameters must be an object' or a['finish_reason'] != 'stop':
                    raise
            else:
                raise AssertionError(row)
            plan, edits = recover_plan(obj)
        except (KeyError, TypeError, ValueError) as err:
            row['error'] = str(err)[:130]
        else:
            row.update(recovered=1, fields=len(edits))
            if pair['selected'] is None:
                target.mkdir(parents=True, exist_ok=True)
                save(target / f'candidate_{i}.json', dict(response_id=response['id'], fields=edits, plan=plan))
    assert bool(sum(x['original'] for x in entries)) == (pair['selected'] is not None) == bool(trial['generation'])
    return entries


def reuse(trial, folder, target):
    n = trial['generation']
    history = read(folder / 'history.json') if n else []
    assert len(history) == n
    selected = read(folder / 'selection.json') if n else []
    for k in sorted({1, n}) if n else [0]:
        h = history[k-1] if n else {}
        row = dict(trial_id=trial['trial_id'], model=trial['model'], attempt=k, first=int(k <= 1), last=int(k == n),
                   response_id='', original=int(bool(h.get('passed'))), signature=0, edits=0, deck=0, passed=0, reason='')
        if 'Use an available helper with its exact argument count after circuit' in (h.get('feedback') or ''):
            assert not h['deck'] and not h['passed']
            response = read(folder / f'generation_{k}/response.json')
            obj, edits = adapt_calls(parse(response['choices'][0]['message']['content']), selected)
            row.update(response_id=response['id'], signature=1, edits=len(edits))
            if edits:
                w = target / f'attempt_{k}'
                w.mkdir(parents=True)
                save(w / 'edit.json', dict(response_id=response['id'], removed=edits, selected=selected, adapted=obj))
                try:
                    text, events = export(json.dumps(obj), selected, w)
                except (KeyError, TypeError, ValueError) as err:
                    row['reason'] = r2_common.redact(str(err))[:200]
                else:
                    assert text and len(events) == len(obj['instances']) and read(w/'equivalent.json')['same']
                    assessment = r2_common.score2(text, CASES[trial['t']], w)
                    row.update(deck=1, passed=int(assessment['passed']), reason=assessment.get('failure_stage') or '')
            else:
                row['reason'] = 'no eligible leading argument'
        yield row


def main():
    b.install()
    install(r2_common)
    root = OUT / 'revised20' / sys.argv[1]
    root.mkdir()
    db = sqlite3.connect((ROOT/'combined/replay.sqlite').as_uri()+'?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    candidates, pairs, calls = [], [], []
    for t in db.execute("select * from trials where pop='dev' and arm='full' order by trial_id"):
        rows = planning(t, OUT/t['evidence'], root/t['trial_id'])
        candidates.extend(rows)
        pairs.append(dict(trial_id=t['trial_id'], model=t['model'], valid=sum(r['original'] for r in rows),
                          recoverable=sum(r['recovered'] for r in rows), fallback=int(not t['generation'] and any(r['recovered'] for r in rows))))
    assert len(pairs) == 360 and len(candidates) == 720
    write(root/'candidates.csv', candidates)
    write(root/'pairs.csv', pairs)
    print('Recovered pairs', collections.Counter(x['model'] for x in pairs if x['fallback']))
    for t in db.execute("select * from trials where pop='dev' and arm='reuse' order by trial_id"):
        calls.extend(reuse(t, OUT/t['evidence'], root/t['trial_id']))
    db.close()
    write(root/'reuse.csv', calls)
    summary = []
    for m in sorted(set(x['model'] for x in pairs)):
        group = [r for r in pairs if r['model'] == m]
        for pos in ['first','last']:
            g = [r for r in calls if r['model'] == m and r[pos]]
            assert len(g) == len(group) == 60
            summary.append(dict(model=m, position=pos, no_plan=sum(r['valid']==0 for r in group),
                                fallback=sum(r['fallback'] for r in group), reuse_original=sum(r['original'] for r in g),
                                signature=sum(r['signature'] for r in g), changed=sum(r['edits']>0 for r in g),
                                exported=sum(r['deck'] for r in g), passes_on_changed=sum(r['passed'] for r in g)))
    write(root/'summary.csv', summary)
    print('COMPLETE',len(summary))

if __name__ == '__main__':
    main()
