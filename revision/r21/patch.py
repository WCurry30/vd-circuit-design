"""Fallback after two invalid plans, and removal of one explicit context argument. No prompt edits."""
import sys, json, sqlite3, shutil, fcntl, time, os
from pathlib import Path
from collections import defaultdict
sys.path.insert(0,'revision/r20')
from interfaces import adapt_calls, recover_plan, r3_paired, parse
import run19 as runner
from run19 import OUT, r6_run, save, read, r2_common
from plan12 import choose
import r4_paired

OLD = runner.ROOT
ROOT = OUT/'revised21'
previous_plan = r6_run.plan_full
previous_export = r4_paired.export
previous_origins = runner.origins
previous_send = runner.wire_send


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


def setup():
    jobs = defaultdict(lambda:defaultdict(list))
    c=sqlite3.connect((OLD/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True)
    c.row_factory=sqlite3.Row
    for r in c.execute("select * from trials where arm='full' and generation=0"):
        assert (OUT/'revised20/lookup'/r['trial_id']/'catalog.json').is_file()
        jobs[r['model']][r['k'],r['t']].extend(['full','equal_call'])
    signature = "select t.*,a.n from trials t join attempts a using(trial_id) where t.arm='reuse' and a.detail like '%exact argument count after circuit%' order by a.n"
    upper=0
    for r in c.execute(signature):
        d=OUT/r['evidence']
        n=r['n']
        obj=parse(read(d/f'generation_{n}/response.json')['choices'][0]['message']['content'])
        fixed,edits=adapt_calls(obj,read(d/'selection.json'))
        if edits and 'reuse' not in jobs[r['model']][r['k'],r['t']]:
            jobs[r['model']][r['k'],r['t']].append('reuse')
            upper+=3-n
    c.close()
    assert set(jobs)=={'v32','qwen36','qwen38'}
    data={m:[[k,t,a] for (k,t),a in sorted(g.items())] for m,g in jobs.items()}
    assert upper+240<=404
    print('eligible',upper+240, {m:(len(g),sum(len(a) for k,t,a in g)) for m,g in data.items()})
    save(ROOT/'scope.json',dict(jobs=data,cap=404,successful_reply_bound=upper+240,trigger='fallback only after both invalid; literal circuit only for selected helper with one extra argument; shared control; no change to earlier valid paths'))
    shutil.copyfile(OLD/'qwen36_probe.json',ROOT/'qwen36_probe.json')


def origins(root,t):
    prior=previous_origins(root,t)
    if runner.live:
        prior.extend(archived[root.name,t])
    return prior


def send(req,folder):
    assert runner.live and runner.agent in ('v32','qwen36','qwen38')
    arm=folder.parent.name
    n=int(folder.name[-1])
    assert folder.name.startswith('generation_') and 1<=n<=3
    assert arm in ('full','equal_call') or (arm=='reuse' and n>1)
    if arm=='reuse':
        assert any(folder.parent.glob('attempt_*/adapter_delta.json'))
    else:
        assert (folder.parent.parent/'full/fallback.json').exists()
    assert not (ROOT/'HALT').exists()
    return previous_send(req,folder)


class Limit:
    def __init__(self,client):
        self.client=client
    def charge(self):
        with (ROOT/'requests.log').open('a+') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            f.seek(0)
            if len(f.readlines())>=404 or runner.stop.exists() or (ROOT/'HALT').exists():
                raise RuntimeError('transport cap or stop')
            print(runner.agent,time.time_ns(),file=f,flush=True)
    def post(self,*args,**kwargs):
        self.charge()
        return self.client.post(*args,**kwargs)
    def stream(self,*args,**kwargs):
        self.charge()
        return self.client.stream(*args,**kwargs)


def run(tag,mode,threads):
    scope=read(ROOT/'scope.json')['jobs']
    assert tag in scope and mode in ('live','replay')
    global archived
    archived=defaultdict(list)
    with sqlite3.connect((OLD/'combined/replay.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        for k,t,src in db.execute("select k,t,evidence from trials where model=? and arm in ('full','reuse')",(tag,)):
            if str(Path(src).parent.parent) not in archived[str(k),t]:
                archived[str(k),t].append(str(Path(src).parent.parent))
    runner.ROOT=ROOT
    runner.origins=origins
    runner.wire_send=send
    r6_run.plan_full=plan_full
    r4_paired.export=export
    runner.init(tag,mode)
    if runner.live:
        runner.api=Limit(runner.api)
    with runner.ThreadPoolExecutor(threads) as pool:
        list(pool.map(runner.work,scope[tag]))
    assert not runner.stop.exists()
    for k,t,arms in scope[tag]:
        d=runner.dest/'main'/k/t
        assert (d/'meter.json').is_file()
        if 'full' in arms:
            assert read(d/'full/fallback.json')['selected']==read(OUT/'revised20/lookup/dev'/tag/k/t/'full/catalog.json')['selected']
        if 'reuse' in arms:
            assert any((d/'reuse').glob('attempt_*/adapter_delta.json'))
    print('COMPLETE',tag,mode)

if __name__=='__main__':
    if sys.argv[1]=='setup':setup()
    else:run(sys.argv[1],sys.argv[2],int(sys.argv[3]))
