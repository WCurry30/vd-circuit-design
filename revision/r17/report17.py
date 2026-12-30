"""Rebuild R14–R17 development tables and an offline evidence index. No live calls."""

from run17 import ROOT, missing, b
from run16 import ROOT as R16, BASE, DEV, PRO, LAST, OUT, CASES, read, save, frozen, r6_run, sys
from variants16 import MODES
from baselines16 import ARMS as PILOTS
import math, random, statistics
from r9_summary import write, compare, load
from r9_audit import classify
from r7_run import names
from facts12 import expected
from diagnose11 import check_xml, flags
from collections import Counter
from datetime import datetime, timezone, timedelta
import json, sqlite3


def price(req, r, m):
    assert req["model"] == r["model"] == m["model"] and req["seed"] == m["seed"]
    assert m["created"] == r["created"] and m["finish"] == r["choices"][0]["finish_reason"] and r["id"]
    u = r["usage"]
    i, o, h = m["input"], m["output"], m["cached"]
    assert (
        (i, o, i + o) == (u["prompt_tokens"], u["completion_tokens"], u["total_tokens"])
        and m["tokens"] == i + o
        and 0 <= h <= i
    )
    assert (
        u.get("prompt_cache_hit_tokens", (u.get("prompt_tokens_details") or {}).get("cached_tokens")) == h
        and u.get("prompt_cache_miss_tokens", i - h) == i - h
    )
    off = 2 <= datetime.fromtimestamp(r["created"], tz=timezone(timedelta(hours=8))).hour < 8
    rates = {
        x["componentCode"]: float(x["realTimePriceCnyUnit"]) / 1000
        for x in S["prices"]
        if x["playgroundName"] == req["model"]
        and (not x["coordinateDesc"] or x["coordinateDesc"].split()[-1].startswith("2点") == off)
    }
    a, b = rates["input-tokens"], rates["output-tokens"]
    c = rates.get("cached-input-tokens", a)
    return round((i - h) * a + h * c + o * b, 8), round(i * a + o * b, 8)


S = read(LAST / "slice_protocol.json")
MODELS = S["models"]
ARMS = S["arms"]
OLD = ["first", "unbound"]
NEW = list(PILOTS) + MODES
RETRY = R16 / "qwen38/2/eda_027/feedback/result.json"
MATRIX = list(PRO["limits"]) + list(PILOTS) + ["similarity", *OLD, *MODES]
assert len(MATRIX) == 13

frozen()
assert [x for x in S["prices"] if x["playgroundName"] == PRO["model"]] == read(DEV / "pricing.json")[
    "model_prices"
]
trials = []
calls = []
attempts = []
delivery = []
raw = {}
links = []
sources = {}
summary = []
contrasts = []
shipping = []
diagnosis = []
base = {r["trial_id"]: r for r in load(DEV / "unified/trials.csv")}


def trial(pop, tag, k, t, arm):
    variant = arm in MODES + OLD + ["similarity"]
    a = "full" if variant else arm
    ref = arm in PRO["limits"] and tag == "v4"
    if ref:
        origin = DEV / "main"
    elif arm == "similarity":
        origin = BASE / "rank_ablation"
    elif arm in OLD:
        origin = LAST / arm
    elif arm in MODES:
        origin = R16 / arm
    elif arm in PILOTS:
        origin = R16 / "baselines"
    elif tag in MODELS and (k,t) in missing():
        origin=ROOT/tag
    elif k=="2" and (tag, t, a) == ("qwen38", "eda_027", "feedback") and RETRY.exists():
        origin = R16 / tag
    else:
        origin = LAST / tag
    d = origin / k / t / a
    current = d.is_relative_to(ROOT)
    tid = f"{pop}/{tag}/{k}/{t}/{arm}"
    cfg = PRO["blocks"][k]
    seed = cfg["seeds"][t]
    h = read(d / "history.json")
    rec = read(d / "result.json")
    n = len(h)
    ok = int(rec["effective"])
    assert (
        rec == r6_run.result(t, a, h, rec["error"])
        and n <= 3
        and (
            n == 3
            or rec["passed"]
            or (n == 0 and rec["error"])
            or (n == 2 and rec["error"] == "timeout_no_response" and a == "feedback")
        )
        and not any(x["passed"] for x in h[:-1])
    )
    bank = d.parent / "full" if a == "equal_call" else d
    plans = sorted(bank.glob("planning_*/request.json"))
    gens = sorted(d.glob("generation_*/request.json"))
    assert len(gens) == n and len(plans) <= PRO["limits"].get("full" if a == "equal_call" else a, [0])[0]
    if a in ("equal_call", "full"):
        assert len(plans) == (0 if arm == "no_preparation" else 3)
    if a == "pure":
        assert 1 <= len(plans) <= 4
    if current:
        replay = ROOT / "replay" / d.relative_to(ROOT)
        for p in [d / "history.json", d / "result.json", *d.glob("attempt_*/binding_gate.json")]:
            assert read(p) == read(replay / p.relative_to(d))
    cc = []
    for f in plans + gens:
        slot = f.parent
        path = str(slot.relative_to(OUT))
        req = read(f)
        r = read(slot / "response.json")
        m = read(slot / "meter.json")
        rid = r["id"]
        stage = m["stage"]
        j = m["ordinal"]
        assert (
            m["task"] == t
            and m["arm"] == slot.parent.name
            and slot.name == f"{stage}_{j}"
            and req["extra_body"] == {"enable_thinking": False}
        )
        assert m["model"] == (PRO["model"] if tag == "v4" else MODELS[tag]) and req[
            "seed"
        ] == seed + j - 1 + (cfg["control_offset"][t] if a == "equal_call" and stage == "generation" else 0)
        if stage == "generation":
            if a == "equal_call":
                assert (
                    req == dict(read(bank / "generation_1/request.json"), seed=req["seed"])
                    and rid != read(bank / "generation_1/response.json")["id"]
                )
            if a in ("feedback", "reuse") and j > 1:
                assert expected(d, j) == req["messages"][-1]["content"]
            if arm == "unbound":
                binds = read(d / "bindings.json")
                assert all(not x["library_id"] and not x["spice_reference"] for x in binds)
                assert json.dumps(binds, ensure_ascii=False) in req["messages"][1]["content"]
        fee, nocache = price(req, r, m)
        o = read(slot / "origin.json")
        source = path if not o["reused"] else o["path"]
        resumed = bool(current and o["reused"] and source.startswith(("revised17/interrupted402/", "revised17/interrupted_timeout/", "revised17/interrupted_local/", "revised17/awaited/")))
        fresh = current and (not o["reused"] or resumed)
        if current:
            rr = ROOT / "replay" / slot.relative_to(ROOT)
            assert read(rr / "origin.json")["reused"] and read(rr / "origin.json")["path"] == path
            for name in ("request.json", "response.json", "meter.json", "timing.json"):
                assert read(slot / name) == read(OUT / source / name) == read(rr / name)
        if variant and stage == "planning":
            assert not fresh
        if rid in raw:
            assert raw[rid] == (req, r, m) and not (fresh and sources[rid] != path)
        raw[rid] = (req, r, m)
        sources[rid] = path
        c = dict(
            trial_id=tid,
            slot=slot.name,
            response_id=rid,
            path=path,
            source=source,
            fresh=int(fresh),
            resumed=int(resumed),
            shared=int(a == "equal_call" and stage == "planning"),
            stage=stage,
            tokens=m["tokens"],
            input=m["input"],
            output=m["output"],
            cached=m["cached"],
            cny=fee,
            nocache=nocache,
        )
        calls.append(c)
        cc.append(c)
    err = rec["error"]
    ev = {}
    for j, x in enumerate(h, 1):
        w = d / f"attempt_{j}"
        ev = read(w / "score.json") if (w / "score.json").is_file() else {}
        assert bool(ev.get("passed")) == x["passed"]
        err = "" if x["passed"] else (ev.get("failure_stage") or "generation")
        detail = flags(w, x)
        attempts.append(
            dict(
                trial_id=tid,
                n=j,
                passed=int(x["passed"]),
                stage=err,
                measured=ev.get("measured"),
                deck=x["deck"],
                **detail,
            )
        )
    if a in ("full", "pure") and arm not in ("unbound", "no_preparation"):
        gate = read(w / "binding_gate.json") if ok else {}
        core = int(bool(gate.get("core")))
        strict = int(bool(gate.get("delivery")))
        pins = 0
        if core:
            pins = check_xml(w / "core")[0]
        parts = read(d / "retrieved.json") if (d / "retrieved.json").exists() else {}
        delivery.append(
            dict(
                trial_id=tid,
                pop=pop,
                model=tag,
                arm=arm,
                k=k,
                t=t,
                core=core,
                strict=strict,
                all_strict=int(bool(strict and parts and all(parts.values()))),
                pins=pins,
                issues=" | ".join(gate.get("issues", [])),
            )
        )

    def total(key, stage=None):
        return round(sum(x[key] for x in cc if not stage or stage == x["stage"]), 8)

    target = CASES[t]["checks"][0]["target"]["value"]
    measured = ev.get("measured")
    if measured is not None:
        assert ev["target"] == target and math.isfinite(measured)
    loss = 1.0 if measured is None else min(1.0, abs(measured - target) / abs(target))
    row = dict(
        trial_id=tid,
        target=target,
        measured=measured,
        loss=loss,
        missing=int(measured is None),
        pop=pop,
        model=tag,
        arm=arm,
        k=k,
        t=t,
        first=int(bool(h and h[0]["passed"])),
        raw=int(rec["passed"]),
        effective=ok,
        filtered=int(ok and not names(h)),
        no_generation=int(n == 0),
        planning=len(plans),
        generation=n,
        tokens=total("tokens"),
        gen_tokens=total("tokens", "generation"),
        prep_cny=total("cny", "planning"),
        cny=total("cny"),
        nocache=total("nocache"),
        incomplete=int(rec["error"] == "timeout_no_response"),
        failure=rec["error"] or err,
        recovery=classify(h[0]["deck"], h[-1]["deck"]) if n > 1 and rec["passed"] else "",
        evidence=str(d.relative_to(OUT)),
    )
    if ref:
        old = base[f"main/{k}/{t}/{a}"]
        for name in ("effective", "filtered", "first", "tokens", "cny"):
            assert row[name] == float(old[name]), (tid, name)
    trials.append(row)


def report(out, complete):
    assert not out.exists()
    for k, p in PRO["blocks"].items():
        for t in p["tasks"]:
            for a in MATRIX if complete else ["full", *MODES]:
                trial("dev", "v4", k, t, a)
    if complete:
        for tag in MODELS:
            for k,block in PRO["blocks"].items():
                for t in block["tasks"]:
                    for a in ARMS:
                        trial("dev",tag,k,t,a)
    assert all(not r['incomplete'] for r in trials)
    previous=load(R16/'combined/trials.csv')
    index={r['evidence']:r for r in trials}
    assert len(index)==len(trials)
    for old in previous:
        new=index[old['evidence']]
        assert all(str(new[j])==old[j] for j in ('arm','model','k','t','raw','effective','filtered','tokens','generation','planning','loss','cny'))
    assert len({x['evidence'] for x in previous})==860
    cases = []
    errors = []
    losses = []
    for pop, model, arm in dict.fromkeys((r["pop"], r["model"], r["arm"]) for r in trials):
        g = [r for r in trials if (r["pop"], r["model"], r["arm"]) == (pop, model, arm)]
        dg = [r for r in delivery if (r["pop"], r["model"], r["arm"]) == (pop, model, arm)]

        def sums(keys):
            return {key: round(sum(r[key] for r in g), 8) for key in keys}

        key = dict(pop=pop, model=model, arm=arm, n=len(g))
        s = sums(
            "first raw effective filtered incomplete no_generation planning generation tokens gen_tokens prep_cny cny nocache".split()
        )
        subset = [c for c in calls if c["trial_id"] in {r["trial_id"] for r in g} and not c["shared"]]
        fresh = [c for c in subset if c["fresh"]]
        assert len(subset) == len(set(c["response_id"] for c in subset))
        subset_ids = {r["trial_id"] for r in g}
        steps = [r for r in attempts if r["trial_id"] in subset_ids]
        terminal = {x["trial_id"]: x for x in steps}
        failed = [r for r in g if not r["raw"]]
        errors.append(
            dict(
                **key,
                failed=len(failed),
                no_generation=sum(r["no_generation"] for r in failed),
                no_deck=sum(not terminal[r["trial_id"]]["deck"] for r in failed if r["generation"]),
                **{
                    b: sum(terminal.get(r["trial_id"], {}).get(b, 0) for r in failed)
                    for b in ["contract", "interface", "structure"]
                },
            )
        )
        for r in g:
            if r["arm"] == "full" and pop == "dev":
                for v in steps:
                    if v["trial_id"] == r["trial_id"]:
                        cases.append(
                            dict(model=model,t=r["t"], k=r["k"], recovery=r["recovery"], target=r["target"], **v)
                        )
        # Loss is defined at raw stop, including a terminal failed or absent measurement.
        if pop == "dev":
            full = {(r["k"], r["t"]): r for r in trials if r["arm"] == "full" and r["pop"] == pop and r["model"]==model}
            bytask = []
            for t in sorted(CASES):
                z = [r for r in g if r["t"] == t]
                assert len(z) == 3
                bytask.append((sum(r["raw"] for r in z), sum(r["loss"] - full[r["k"], t]["loss"] for r in z)))
            rng = random.Random(24031)
            samp = []
            for _ in range(10000):
                b = rng.choices(bytask, k=20)
                samp.append(tuple(sum(y[j] for y in b) / 60 for j in range(2)))
            ci, delta = [sorted(v) for v in zip(*samp)]
            losses.append(
                dict(
                    **key,
                    spr=s["raw"] / 60,
                    lo=ci[249],
                    hi=ci[9749],
                    mean_loss=statistics.mean(x["loss"] for x in g),
                    missing=sum(x["missing"] for x in g),
                    clipped=sum(x["loss"] == 1 and not x["missing"] for x in g),
                    loss_minus_full=sum(x[1] for x in bytask) / 60,
                    loss_lo=delta[249],
                    loss_hi=delta[9749],
                )
            )
        summary.append(
            dict(
                **key,
                **s,
                by2=sum(x["passed"] for x in steps if x["n"] <= 2),
                per_success=round(s["cny"] / s["effective"], 8) if s["effective"] else "",
                fresh=len(fresh),
                reused=len(subset) - len(fresh),
                new_cny=round(sum(c["cny"] for c in fresh), 8),
            )
        )
        if dg:
            shipping.append(
                dict(
                    **key,
                    **{name: sum(d[name] for d in dg) for name in ["core", "strict", "all_strict", "pins"]},
                )
            )
        if arm != "full":
            rows = [r for r in trials if (r["pop"], r["model"]) == (pop, model)]
            drop = {(r["k"], r["t"]) for r in rows if r["arm"] in ("full", arm) and r["incomplete"]}
            rows = [r for r in rows if (r["k"], r["t"]) not in drop]
            for metric in ["first", "effective", "filtered"]:
                contrasts.append(dict(pop=pop, model=model, **compare(rows, metric, arm)))
        for field in ["failure", "recovery"]:
            for reason, count in Counter(r[field] for r in g if r[field]).items():
                diagnosis.append(dict(**key, field=field, reason=reason, count=count))
    out.mkdir()
    for name, rows in [
        ("trials", trials),
        ("calls", calls),
        ("attempts", attempts),
        ("delivery", delivery),
        ("summary", summary),
        ("shipping", shipping),
        ("paired", contrasts),
        ("breakdown", diagnosis),
        ("loss", losses),
        ("case_steps", cases),
        ("terminal_errors", errors),
    ]:
        write(out / (name + ".csv"), rows)
    db = sqlite3.connect(out / "replay.sqlite")
    db.execute("create table raw(response_id text primary key,request text,response text,meter text)")
    db.executemany(
        "insert into raw values(?,?,?,?)",
        [(i, *[json.dumps(x, ensure_ascii=False) for x in v]) for i, v in raw.items()],
    )
    for name, rows in [
        ("trials", trials),
        ("calls", calls),
        ("attempts", attempts),
        ("delivery", delivery),
        ("late", load(LAST / "late/rows.csv")),
        ("summary", summary),
        ("loss", losses),
        ("paired", contrasts),
        ("terminal_errors", errors),
    ]:
        cols = ",".join('"' + c + '"' for c in rows[0])
        db.execute(f"create table {name}({cols})")
        db.executemany(
            "insert into " + name + " values(" + ",".join("?" for _ in rows[0]) + ")",
            [list(r.values()) for r in rows],
        )
    db.executescript(
        "create unique index identifier on trials(trial_id);create unique index unit on calls(trial_id,slot);create view trace as select c.*,r.request,r.response,r.meter from calls c join raw r using(response_id);"
    )
    db.commit()
    assert db.execute("pragma integrity_check").fetchone() == ("ok",)
    db.close()
    new = [r for r in calls if r["fresh"] and not r["shared"]]
    assert len({r["response_id"] for r in new}) == len(new)
    assert len(trials) == 1260
    timeouts=load(R16/'combined/transport.csv')
    for tag in MODELS:
        for pattern in ('retry_*.json','transport.json'):
            for f in sorted((ROOT/tag).rglob(pattern)):
                timeouts.append(dict(event=str(f.relative_to(OUT)),error=read(f)['error'],restored=int((f.parent/'response.json').exists())))
    for checkpoint in [ROOT/'interrupted402',ROOT/'interrupted_timeout',ROOT/'interrupted_local',ROOT/'awaited']:
        if not checkpoint.exists():continue
        for pattern in ('retry_*.json','transport.json'):
            for f in sorted(checkpoint.rglob(pattern)):
                event=read(f)
                if event['error']=='AssertionError':continue # local stop, no further transmission
                restored=ROOT/f.parent.relative_to(checkpoint)
                assert read(f.parent/'request.json')==read(restored/'request.json')
                timeouts.append(dict(event=str(f.relative_to(OUT)),error=event['error'],restored=int((restored/'response.json').exists())))
        stored=load(ROOT/'billing_stop/responses.csv')
        assert {r['response_id'] for r in stored}<={r['response_id'] for r in new}
    assert all(int(r['restored']) for r in timeouts)
    write(out / "transport.csv", timeouts)
    save(
        out / "audit.json",
        dict(
            frozen=frozen(),
            unique=len(raw),
            links=len(calls),
            new=len(new),
            unmetered=len(timeouts),
            incomplete=sum(r["incomplete"] for r in trials),
            new_cny=round(sum(r["cny"] for r in new), 8),
            trials=len(trials),
            replayed=sum(r["evidence"].startswith("revised17/") for r in trials),
            attempts=len(attempts),
            decks=sum(bool(r["deck"]) for r in attempts),
        ),
    )
    print(read(out / "audit.json"))


if __name__ == "__main__":
    report(ROOT / sys.argv[1], True)
