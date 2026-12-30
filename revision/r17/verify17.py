"""Independent archive checks. Python standard library only, without network access or inference."""

import csv, sqlite3, tarfile, sys, json, re, tempfile
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone, timedelta


def rows(file):
    with file.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def obj(file):
    return json.loads(file.read_text())


import xml.etree.ElementTree as ET
def check_xml(d):
    spec = obj(d / "projection.json")
    symbols = obj(d / "symbols.json")
    tree = ET.parse(d / "design.xml")
    pins = {}
    for net in tree.findall("./nets/net"):
        label = net.get("name").lstrip("/")
        for node in net.findall("node"):
            key = node.get("ref") + ":" + node.get("pin")
            assert key not in pins
            pins[key] = "0" if label == "GND" else label
    assert pins == spec["nets"]
    parts = {
        x.get("ref"): (x.find("libsource").get("part"), x.findtext("value"))
        for x in tree.findall("./components/comp")
    }
    assert set(parts) == set(symbols) - set(spec["power"].values())
    deck = list(spec["fixture"])
    for name, keys, value in spec["devices"]:
        uid = keys[0].split(":")[0]
        assert parts[uid] == (symbols[uid]["lib_id"], value)
        deck.append([name, *[pins[k] for k in keys], value])
    assert (d / "remapped/input.cir").read_text().splitlines()[1:-1] == [" ".join(x) for x in deck]
    assert obj(d / "remapped/joint_evaluation.json")["passed"]
    return len(pins), len(parts), sum(x == ["fixture"] for x in spec["rail_sources"].values())


def auxiliary(root,db,info):
    aux=root/'aux';base=root/'combined';summary=obj(base/'total.json')
    previous=rows(root/'previous_trials.csv');assert len(previous)==900
    current={r['evidence']:r for r in db.execute('select * from trials')}
    for r in previous:
        item=current[r['evidence']]
        for k in ('model','arm','k','t','raw','effective','filtered','generation','planning','loss','tokens','cny'):
            assert str(item[k])==r[k]
    assert len({r['evidence'] for r in previous})==summary['reused_trials']==860
    for file in aux.glob('*.csv'):
        assert file.stem.isidentifier()
        content=rows(file);query=list(db.execute('select * from '+file.stem));assert len(query)==len(content)
        assert all(all(str(y[k])==v or (k in ('cny','nocache') and abs(float(y[k])-float(v))<1e-9) for k,v in x.items()) for x,y in zip(content,query))
    inventory=db.execute('select count(*),count(distinct response_id) from response_inventory').fetchone()
    assert inventory[0]==inventory[1]==summary['unique_responses']==info['unique']+241
    assert db.execute('select count(*) from aux_raw join raw using(response_id)').fetchone()[0]==60
    ac=list(db.execute('select * from aux_trace'));assert len(ac)==301
    design=obj(root/'revised17/selection/design.json');tasks=design['tasks'];assert len(tasks)==50
    rate=obj(root/'slice_protocol.json')['prices']; fresh=0;extra=0
    for c in ac:
        q,y,m=[json.loads(c[k]) for k in ('request','response','meter')]
        assert [q,y,m]==[obj(root/c['path']/(k+'.json')) for k in ('request','response','meter')]
        assert [q,y,m]==[obj(root/c['source']/(k+'.json')) for k in ('request','response','meter')]
        task=tasks[c['task']]; assert q['model']==y['model']==m['model']==design['model']
        assert y['id']==c['response_id'] and q['seed']==m['seed'] and m['task']==c['task']
        assert q['seed']==(task['choose_seed'] if c['mode']=='chooser' else task['seed']+m['ordinal']-1+int(c['mode']=='no_elaboration'))
        assert y['usage']['total_tokens']==c['tokens']==c['input']+c['output']==m['tokens']
        assert y['usage']['prompt_tokens']==c['input'] and y['usage']['completion_tokens']==c['output'] and m['cached']==c['cached']
        off=2<=datetime.fromtimestamp(y['created'],tz=timezone(timedelta(hours=8))).hour<8
        rates={x['componentCode']:float(x['realTimePriceCnyUnit'])/1000 for x in rate if x['playgroundName']==q['model'] and (not x['coordinateDesc'] or off==x['coordinateDesc'].endswith('时段: 2点～8点'))}
        fee=rates['input-tokens']*(c['input']-c['cached'])+rates.get('cached-input-tokens',rates['input-tokens'])*c['cached']+rates['output-tokens']*c['output']
        assert abs(fee-c['cny'])<1e-8
        if c['fresh']:fresh+=1;extra+=fee
        if c['mode']=='chooser':
            candidates=obj(root/'revised17/selection/full'/c['task']/'full/candidates.json')
            assert json.loads(q['messages'][1]['content'])==dict(requirement=task['requirement'],summary=candidates['summary'],options={k:candidates['candidates'][task[k]].get('plan') for k in ('A','B')})
        if c['mode']=='no_elaboration':assert 'Component-role summary (advisory)' not in q['messages'][-1]['content']
    assert fresh==summary['new_aux_responses']==240 and abs(extra+info['new_cny']-summary['new_total_cny'])<1e-7
    assert summary['new_total']==info['new']+fresh and summary['new_total']+summary['reused_responses']==inventory[0]
    pl={(r['task'],r['mode']):r for r in rows(aux/'planning.csv')};assert len(pl)==550
    parts=defaultdict(list)
    for r in rows(aux/'planning_parts.csv'):parts[r['task'],r['mode']].append(r['lib_id'] or None)
    for (t,m),r in pl.items():
        ids=json.loads(r['ids']);gold=tasks[t]['gold'];values=json.loads(r['covered'])
        assert parts[t,m]==ids and len(ids)==int(r['queries']) and len(gold)==len(values) and gold==json.loads(r['gold'])
        assert int(r['hits'])==sum(bool(v) for v in ids)
        assert abs(float(r['recall'])-sum(values)/len(values))<1e-10 and abs(float(r['rhr'])-int(r['hits'])/max(1,len(ids)))<1e-10
        if m in ('full','no_elaboration','no_elaboration_requery'):
            prefix=root/'revised17';name=m
            if m.endswith('_requery'):prefix=prefix/'stable1';name='no_elaboration'
            d=prefix/'selection'/name/t/'full'
            assert ids==[(v or {}).get('lib_id') for v in (obj(d/'retrieved.json') or {}).values()]
            assert str(obj(d/'candidates.json')['selected'])==r['selected']
    for t in tasks:
        assert pl[t,'full']['selected']==pl[t,'zh_only']['selected'] and pl[t,'en_bonus']['selected']==pl[t,'en_only']['selected']
        assert pl[t,'full']['recall']==pl[t,'en_bonus']['recall'] and pl[t,'no_elaboration']['recall']==pl[t,'no_elaboration_requery']['recall']
    for r in rows(aux/'scores.csv'):assert abs(float(r['zh'])+float(r['bonus'])-float(r['score']))<1e-5
    for r in rows(aux/'planning_summary.csv'):
        g=[x for x in pl.values() if x['layer']==r['layer'] and x['mode']==r['mode']];assert len(g)==int(r['n'])
        for k in ('recall','rhr'):assert abs(sum(float(x[k]) for x in g)/len(g)-float(r[k]))<1e-10
    assert sum(r['file']=='retrieved.json' for r in rows(aux/'lookup_drift.csv'))==3
    board=rows(aux/'board.csv')[0];d=root/'revised17/board'/Path(board['source']).parent/'attempt_1'
    assert (d/'design.xml').is_file() and (d/'design.kicad_sch').is_file() and board['matched_pins']=='8'
    pins=obj(d/'pins.json');expected={}
    for uid,nets in pins['mapping']['nets'].items():
        if uid=='G':continue
        for j,label in enumerate(nets,1):expected[f'{uid}:{j}']='0' if label=='GND' else label
    actual={}
    for net in ET.parse(d/'design.xml').findall('./nets/net'):
        for node in net.findall('node'):
            k=node.get('ref')+':'+node.get('pin');assert k not in actual
            actual[k]='0' if net.get('name')=='GND' else net.get('name')
    assert expected==actual==pins['from_xml'] and len(actual)==8
    assert (d/'generated.dat').read_text().split()==(d/'from_xml.dat').read_text().split() and len((d/'generated.dat').read_text().split())==2802
    held=rows(aux/'held_trials.csv');assert len(held)==150
    for r in rows(aux/'held_summary.csv'):
        g=[x for x in held if x['pop']==r['pop'] and x['arm']==r['arm']];assert len(g)==10
        for k in ('raw','effective','filtered','tokens','cny'):assert abs(sum(float(x[k]) for x in g)-float(r[k]))<1e-7
    assert len(rows(aux/'held_delivery.csv'))==60
    byid={t['trial_id']:t for t in current.values()}
    for r in rows(base/'shipping.csv'):
        group=list(db.execute('select * from delivery where model=? and arm=?',(r['model'],r['arm'])))
        assert len(group)==int(r['n'])==60
        for k in ('core','strict','all_strict','pins'):assert sum(x[k] for x in group)==int(r[k])
        for u in group:
            trial=byid[u['trial_id']]
            if not trial['effective']:assert not u['core'] and not u['strict'] and not u['all_strict'];continue
            d=root/trial['evidence'];gate=obj(d/f"attempt_{trial['generation']}"/'binding_gate.json')
            assert bool(gate['core'])==bool(u['core']) and bool(gate['delivery'])==bool(u['strict'])
            retrieved=obj(d/'retrieved.json') if (d/'retrieved.json').exists() else {}
            assert bool(u['all_strict'])==bool(retrieved and all(retrieved.values()) and u['strict'])
    for r in rows(base/'offsets.csv'):
        p=obj(root/'protocol.json')['reference']['blocks']
        g=[t for t in current.values() if t['model']==r['model'] and t['arm']==r['arm'] and p[t['k']]['control_offset'][t['t']]==int(r['offset'])]
        assert len(g)==int(r['n'])
        for k in ('first','effective','filtered'):assert sum(t[k] for t in g)==int(r[k])

    streamed=list((root/'revised17/qwen38').rglob('stream_events.json'))
    for f in streamed:
        request=obj(f.parent/'request.json');response=obj(f.parent/'response.json')
        assert obj(f.parent/'stream_request.json')==dict(request,stream=True,stream_options={'include_usage':True})
        events=obj(f)['events'];parts=[c for e in events for c in e['choices']]
        assert all(e['model']==request['model'] and e['id']==response['id'] for e in events)
        assert ''.join(c.get('delta',{}).get('content','') for c in parts)==response['choices'][0]['message']['content']
        assert [c['finish_reason'] for c in parts if c.get('finish_reason')]==[response['choices'][0]['finish_reason']]
        assert [e['usage'] for e in events if e.get('usage')][-1]['total_tokens']==response['usage']['total_tokens']
    print('SSE transfers',len(streamed))
    partial=rows(root/'revised17/billing_stop/responses.csv')
    index={r['response_id']:r for r in db.execute('select * from calls where fresh=1 and shared=0')}
    assert len(partial)==len(set(x['response_id'] for x in partial))==1412
    for x in partial:
        r=index[x['response_id']];assert (r['path'],r['tokens'])==(x['path'],int(x['tokens']))
        assert abs(float(x['cny'])-r['cny'])<1e-8
    for r in db.execute('select * from trace where resumed=1'):
        for name in ('request','response','meter'):
            assert json.loads(r[name])==obj(root/r['source']/(name+'.json'))
    paused=obj(root/'revised17/billing_stop/checkpoint.json')
    assert abs(paused['metered_cny']+summary['after_recharge_cny']-summary['new_total_cny'])<1e-7
    assert all(sum(int(r['n']) for r in rows(base/'model_diagnostics.csv') if r['model']==m and r['stage']==s)==60 for m in ('v4','v32','qwen38') for s in ('initial','terminal'))
    gaps={r['trial_id'] for r in rows(base/'strict_gaps.csv')}
    assert gaps=={r['trial_id'] for r in rows(base/'delivery.csv') if r['arm'] in ('full','pure') and r['strict']!=r['all_strict']}
    print(summary)


def verify(root):
    folder = root / "combined"
    info = obj(folder / "audit.json")
    protocol = obj(root / "slice_protocol.json")
    assert (
        protocol["tasks"] == sorted(obj(root / "protocol.json")["reference"]["blocks"]["2"]["tasks"])[::2]
    )
    con = sqlite3.connect((folder / "replay.sqlite").as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    assert con.execute("pragma integrity_check").fetchone()[0] == "ok"
    assert con.execute("select count(*) from raw").fetchone()[0] == info["unique"]
    trials = {r["trial_id"]: r for r in con.execute("select * from trials")}
    assert len(trials) == 1260 == info["trials"] and info["replayed"] == 400 - info["incomplete"]
    money = 0
    new = set()
    trace = defaultdict(list)
    refs = set()
    for r in con.execute("select * from trace"):
        tid = r["trial_id"]
        trace[tid].append(r)
        refs.add(r["response_id"])
        q, y, m = [json.loads(r[k]) for k in ("request", "response", "meter")]
        tag = trials[tid]["model"]
        assert y["id"] == r["response_id"] and q["model"] == y["model"] == m["model"] == protocol[
            "models"
        ].get(tag, protocol["reference"])
        assert (
            q["seed"] == m["seed"]
            and m["tokens"] == y["usage"]["total_tokens"] == r["input"] + r["output"] == r["tokens"]
        )
        assert m["finish"] == y["choices"][0]["finish_reason"] in ("stop", "length")
        off = 2 <= datetime.fromtimestamp(y["created"], tz=timezone(timedelta(hours=8))).hour < 8
        rates = {
            z["componentCode"]: float(z["realTimePriceCnyUnit"]) / 1000
            for z in protocol["prices"]
            if z["playgroundName"] == q["model"]
            and (not z["coordinateDesc"] or off == z["coordinateDesc"].endswith("时段: 2点～8点"))
        }
        i = rates["input-tokens"]
        bill = (
            i * (r["input"] - r["cached"])
            + rates.get("cached-input-tokens", i) * r["cached"]
            + rates["output-tokens"] * r["output"]
        )
        assert abs(bill - r["cny"]) < 1e-8
        if r["fresh"] and not r["shared"]:
            assert r["response_id"] not in new
            new.add(r["response_id"])
            money += bill
        path = Path(r["path"])
        assert path.parts[0] in ["revised14", "revised15", "revised16", "revised17"]
        here = root / path
        assert (
            obj(here / "request.json") == q
            and obj(here / "response.json") == y
            and obj(here / "meter.json") == m
        )
    assert len(refs) == info["unique"] and len(new) == info["new"] and abs(money - info["new_cny"]) < 1e-7
    assert sum(map(len, trace.values())) == info["links"]
    for tid, t in trials.items():
        p = Path(t["evidence"])
        d = root / p
        h = obj(d / "history.json")
        rec = obj(d / "result.json")
        n = len(h)
        calls = trace[tid]
        assert n == t["generation"] <= 3 and not any(x["passed"] for x in h[:-1])
        assert bool(h and h[-1]["passed"]) == bool(t["raw"]) == rec["passed"] and t["effective"] == int(
            rec["effective"]
        )
        assert len(calls) == n + t["planning"] and len({c["response_id"] for c in calls}) == len(calls)
        assert (
            sum(c["tokens"] for c in calls) == t["tokens"]
            and abs(sum(c["cny"] for c in calls) - t["cny"]) < 1e-7
        )
        if t["pop"] == "slice":
            assert t["t"] in protocol["tasks"] and t["k"] == "2"
        if t["arm"] == "equal_call" and n:
            first = next(c for c in trace[tid.replace("/equal_call", "/full")] if c["slot"] == "generation_1")
            for c in calls:
                if c["stage"] == "generation":
                    assert (
                        json.loads(c["request"])["messages"] == json.loads(first["request"])["messages"]
                        and c["response_id"] != first["response_id"]
                    )
        if t["arm"] == "unbound":
            assert not obj(d / "retrieved.json")
        if t["arm"] == "first":
            assert obj(d / "candidates.json")["selected"] == 0
        assert len(list(d.glob("*/transport.json"))) == 0
    for s in rows(folder / "summary.csv"):
        g = [r for r in trials.values() if all(r[k] == s[k] for k in ["pop", "model", "arm"])]
        assert len(g) == int(s["n"])
        for field in "first raw effective filtered planning generation tokens cny nocache".split():
            assert abs(sum(r[field] for r in g) - float(s[field])) < 1e-7
    for s in rows(folder / "paired.csv"):
        g = {
            (r["k"], r["t"], r["arm"]): r[s["metric"]]
            for r in trials.values()
            if r["pop"] == s["pop"] and r["model"] == s["model"]
        }
        diff = defaultdict(int)
        pairs = []
        for (k, t, a), v in g.items():
            if a == "full" and not any(
                r["pop"] == s["pop"]
                and r["model"] == s["model"]
                and r["k"] == k
                and r["t"] == t
                and r["arm"] in ("full", s["other"])
                and r["incomplete"]
                for r in trials.values()
            ):
                delta = v - g[k, t, s["other"]]
                diff[t] += delta
                pairs.append(delta)
        assert (
            len(pairs) == int(s["pairs"])
            and pairs.count(1) == int(s["wins"])
            and pairs.count(-1) == int(s["losses"])
        )
        null = [0]
        for x in diff.values():
            if x:
                null = [j + v for j in null for v in (x, -x)]
        assert sum(abs(z) >= abs(sum(pairs)) for z in null) / len(null) == float(s["task_swap_p"])
    assert obj(root / "protocol.json")["frozen"] == info["frozen"] == 229
    assert len({r["evidence"] for r in trials.values()}) == 1260
    assert sum(r["incomplete"] for r in trials.values()) == info["incomplete"]
    assert len(rows(folder / "transport.csv")) == info["unmetered"]
    grid = obj(root / "protocol.json")["reference"]["blocks"]
    bench = obj(root / "requirements.json")
    baseline = {
        (r["k"], r["t"], r["a"]): r["messages"] for r in obj(root / "baseline_protocol.json")["slots"]
    }
    assert len(baseline) == 120
    for tid, r in trials.items():
        k, t, a = r["k"], r["t"], r["arm"]
        p = grid[k]
        last = r["generation"]
        d = root / r["evidence"]
        steps = list(con.execute("select * from attempts where trial_id=? order by n", (tid,)))
        assert len(steps) == last and (last == 3 or r["raw"] or r["no_generation"] or r["incomplete"])
        for z in steps:
            file = d / f"attempt_{z['n']}/score.json"
            ev = obj(file) if file.exists() else {}
            assert z["passed"] == bool(ev.get("passed")) and z["measured"] == ev.get("measured")
        y = bench[t]["checks"][0]["target"]["value"]
        m = steps[-1]["measured"] if steps else None
        assert (
            y == r["target"]
            and r["measured"] == m
            and r["loss"] == (min(1, abs(m - y) / abs(y)) if m is not None else 1)
        )
        for c in trace[tid]:
            q = json.loads(c["request"])
            j = int(c["slot"].split("_")[-1])
            g = c["stage"] == "generation"
            assert q["seed"] == p["seeds"][t] + j - 1 + (
                p["control_offset"][t] if g and a == "equal_call" else 0
            )
            if a in ("direct", "spicepilot"):
                assert q["messages"] == baseline[k, t, a] and g
            if c["fresh"]:
                assert c["path"].startswith("revised17/")
            if a == "no_preparation":
                assert g and not obj(d / "bindings.json") and not obj(d / "rail_policy.json")["planned"]
            if a == "no_family_prompts" and g:
                assert "Generate one complete Ngspice circuit." in q["messages"][0]["content"]
            if a == "no_cleanup" and g and j == 1:
                assert c["response_id"] == next(
                    x["response_id"]
                    for x in trace[tid.replace("/no_cleanup", "/full")]
                    if x["slot"] == "generation_1"
                )
    for r in rows(folder / "loss.csv"):
        g = [x for x in trials.values() if x["pop"] == "dev" and r["model"] == x["model"] and r["arm"] == x["arm"]]
        assert len(g) == 60 and abs(sum(x["loss"] for x in g) / 60 - float(r["mean_loss"])) < 1e-8
    for r in rows(folder / "delivery.csv"):
        if int(r["core"]):
            x = trials[r["trial_id"]]
            d = root / x["evidence"] / f"attempt_{x['generation']}/core"
            assert check_xml(d)[0]==int(r["pins"])
            assert (
                obj(d / "remapped/joint_evaluation.json")["passed"]
                and (d / "design.xml").stat().st_size
                and (d / "design.kicad_sch").stat().st_size
            )
    for r in rows(folder / "transport.csv"):
        path = root / r["event"]
        assert obj(path)["error"] == r["error"]
        if r["restored"] == "1" and r["event"].startswith("revised15/"):
            target = (
                root / "revised16" / "qwen38/2/eda_027/feedback/generation_3"
                if "eda_027" in r["event"]
                else root / "revised15" / Path(*Path(r["event"]).parts[2:-1])
            )
            assert (
                obj(path.parent / "request.json") == obj(target / "request.json")
                and (target / "response.json").exists()
            )
    look = rows(folder / "lookup_trials.csv")
    parts = rows(folder / "lookup_parts.csv")
    assert len(look) == 110
    for z in rows(folder / "lookup.csv"):
        group = [u for u in look if u["pop"] == z["pop"]]
        sub = [u for u in parts if u["pop"] == z["pop"]]
        assert (
            len(group) == int(z["n"])
            and len(sub) == int(z["queries"])
            and sum(u["on"] != u["off"] for u in sub) == int(z["changed"])
        )
        for key in ("on", "off"):
            assert abs(sum(float(u[key]) for u in group) / len(group) - float(z[key])) < 1e-8
    for item in obj(root / "revised15/contrast/archive_sources.json"):
        if item["task"] in bench:
            assert item["requirement"] == bench[item["task"]]["user_requirement"]
    flags = rows(folder / "terminal_audit.csv")
    assert {r["trial_id"] for r in flags} == {k for k, t in trials.items() if not t["raw"]}
    for agg in rows(folder / "terminal_summary.csv"):
        group = [r for r in flags if all(r[k] == agg[k] for k in ("pop", "model", "arm"))]
        assert len(group) == int(agg["failed"])
        for key in list(agg)[4:]:
            assert int(agg[key]) == sum(int(x[key]) for x in group)
    old = root / "revised15/qwen38/2/eda_027/feedback"
    fixed = root / "revised16/qwen38/2/eda_027/feedback"
    assert obj(old / "result.json")["error"] == "timeout_no_response"
    assert (
        obj(old / "history.json") == obj(fixed / "history.json")[:2] and len(obj(fixed / "history.json")) == 3
    )
    assert len(rows(folder / "case_steps.csv")) == sum(
        r["generation"] for r in trials.values() if r["arm"] == "full" and r["pop"] == "dev"
    )
    auxiliary(root,con,info)
    con.close()
    print(info, "offline verification OK")


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        seen = set()
        stage = []
        with tarfile.open(base / "r17_archive.tar.gz") as arc:
            for member in arc:
                p = Path(member.name)
                assert not p.is_absolute() and ".." not in p.parts and p not in seen and member.isfile()
                seen.add(p)
                b = arc.extractfile(member).read()
                assert not re.search(rb"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", b), p
                f = root / p
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b)
                if len(p.parts) == 1 or (
                    len(p.parts) == 2 and p.parts[0] in ("combined", "aux", "contrast", "legacy", "late", "scripts")
                ):
                    stage.append(p)
        verify(root)
        if "--stage" in sys.argv:
            for p in stage:
                f = base / p
                f.parent.mkdir(exist_ok=True)
                src = (root / p).read_bytes()
                if not f.exists():
                    with f.open("xb") as fh:
                        fh.write(src)
                assert f.read_bytes() == src
