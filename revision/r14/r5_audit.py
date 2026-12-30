"""Offline recheck, including paid and standalone cost, same-prompt controls and KiCad export."""

from datetime import datetime, timedelta, timezone
from math import comb
from statistics import median
import sys, json
from r5_run import R5, protocol, result, CASES, save, read, REQUEST, Catalog, assess
from r2_common import table, score2, statements
from paired_stats import bootstrap
from r4_loop import check, response


def ledger(root, protocol):
    prices = read(R5 / "pricing.json")["model_prices"]
    rates = {
        (p["coordinateDesc"].split()[-1].startswith("2点"), p["componentCode"]): float(
            p["realTimePriceCnyUnit"]
        )
        / 1000
        for p in prices
    }
    ids = set()
    calls = []
    for path in sorted(root.glob("*/*/*/request.json")):
        d = path.parent
        req = read(path)
        r = read(d / "response.json")
        m = read(d / "meter.json")
        u = r["usage"]
        assert r["id"] not in ids and r["choices"][0]["finish_reason"] in ("stop", "length")
        ids.add(r["id"])
        assert (
            m["model"] == r["model"] == req["model"] == REQUEST
            and m["seed"] == req["seed"]
            and req["extra_body"] == {"enable_thinking": False}
        )
        assert str(d.relative_to(root)) == f"{m['task']}/{m['arm']}/{m['stage']}_{m['ordinal']}"
        i, o, h = m["input"], m["output"], m["cached"]
        assert (i, o, h, i - h, i + o) == (
            u["prompt_tokens"],
            u["completion_tokens"],
            u["prompt_cache_hit_tokens"],
            u["prompt_cache_miss_tokens"],
            u["total_tokens"],
        ) and i + o == m["tokens"]
        off = 2 <= datetime.fromtimestamp(r["created"], tz=timezone(timedelta(hours=8))).hour < 8
        a, b, c = [rates[off, k] for k in ("input-tokens", "output-tokens", "cached-input-tokens")]
        assert m["created"] == r["created"]
        calls.append(
            dict(
                **m,
                path=str(d.relative_to(root)),
                seconds=read(d / "timing.json")["seconds"],
                cny=round((i - h) * a + o * b + h * c, 8),
                nocache=round(i * a + o * b, 8),
            )
        )
    assert len(calls) == len(list(root.rglob("response.json"))) <= protocol["cap"]
    assert sum(len(read(root / t / "meter.json")) for t in protocol["tasks"]) == len(calls)
    return calls


def changes(x, y):
    if not x or not y:
        return "generation"
    try:
        u, v = [statements(z) for z in (x, y)]
    except ValueError:
        return "parse"
    if sorted(u) == sorted(v):
        return "format"
    if sorted(r[1:] for r in u) == sorted(r[1:] for r in v):
        return "name"
    if sorted((r[0][0], *r[1:-1]) for r in u) == sorted((r[0][0], *r[1:-1]) for r in v):
        return "value_or_model"
    return "wiring_or_mixed"


def stats(sub):
    return dict(
        calls=len(sub),
        tokens=sum(m["tokens"] for m in sub),
        seconds=round(sum(m["seconds"] for m in sub), 3),
        cny=round(sum(m["cny"] for m in sub), 8),
        nocache=round(sum(m["nocache"] for m in sub), 8),
    )


def audit(batch, name):
    root = (R5 / "continued" if batch == "medium" else R5) / batch
    p = protocol(batch)
    assert p == read(root / "protocol.json") and read(root / "completed.json")["tasks"] == p["tasks"]
    dest = R5 / name
    dest.mkdir()
    cat = Catalog()
    calls = ledger(root, p)
    trials = []
    details = []
    shipping = []
    shared = []
    stages = []
    comparisons = []
    selections = []
    for t in p["tasks"]:
        case = CASES[t]
        first = root / t / "full/generation_1/request.json"
        for arm in p["orders"][t]:
            src = root / t / arm
            hist = read(src / "history.json")
            rec = read(src / "result.json")
            assert rec == result(t, arm, hist, rec["error"]) and not any(h["passed"] for h in hist[:-1])
            assert len(hist) <= 3 and (len(hist) == 3 or rec["passed"] or rec["error"])
            spend = [x for x in calls if x["task"] == t and x["arm"] == arm]
            gen = [x for x in spend if x["stage"] == "generation"]
            prep = [x for x in spend if x["stage"] == "planning"]
            assert len(gen) == len(hist) and len(prep) <= p["limits"][arm][0]
            if arm == "full":
                assert len(prep) == 3
            if arm == "equal_call":
                prep = [
                    x
                    for x in calls
                    if x["task"] == t and x["arm"] == "full" and x["stage"] == "planning"
                ]
                if first.exists():
                    for f in ["bindings.json", "retrieved.json", "plan.json"]:
                        assert read(src / f) == read(root / t / "full" / f)
                    assert gen
                else:
                    assert not gen
            if arm in ("full", "pure") and (src / "plan.json").exists():
                data = read(src / "retrieved.json")
                for item in read(src / "plan.json")["components"]:
                    uid = item["uid"]
                    v = data[uid] or {}
                    selections.append(
                        dict(
                            task=t,
                            arm=arm,
                            uid=uid,
                            query=item["search_query"],
                            parameters=json.dumps(item.get("parameters")),
                            symbol=v.get("lib_id"),
                            pins=len(
                                set(
                                    str(x["num"])
                                    for x in v.get("pins", [])
                                    if not str(x["num"]).startswith("MP")
                                )
                            ),
                        )
                    )
            for stage, items in [("preparation", prep), ("first", gen[:1]), ("further", gen[1:])]:
                stages.append(dict(task=t, arm=arm, stage=stage, **stats(items)))
            gate = {}
            failure = rec["error"]
            events = 0
            for n, h in enumerate(hist, 1):
                work = src / f"attempt_{n}"
                d = src / f"generation_{n}"
                req = read(d / "request.json")
                gate = {}
                assert req["seed"] == p["seeds"][t] + n - 1
                if arm == "equal_call":
                    assert (
                        req == dict(read(first), seed=req["seed"]) and not (d / "advice.json").exists()
                    )
                    shared.append(
                        dict(
                            task=t,
                            n=n,
                            identical_except_seed=True,
                            seed=req["seed"],
                            passed=h["passed"],
                            same_first_deck=(
                                h["deck"] == read(root / t / "full/history.json")[0]["deck"]
                            )
                            if n == 1
                            else None,
                        )
                    )
                out = dest / "simulation" / t / arm / work.name
                ev = {}
                mismatch = []
                if h["deck"]:
                    ev = score2(h["deck"], case, out)
                    old = read(work / "score.json")
                    assert ev["passed"] == old["passed"] == h["passed"] and ev.get(
                        "measured"
                    ) == old.get("measured")
                    if (work / "evaluation/joint_evaluation.json").exists():
                        for key in ["structure", "passed"]:
                            assert (
                                read(work / "evaluation/joint_evaluation.json")[key]
                                == read(out / "evaluation/joint_evaluation.json")[key]
                            )
                    gate = assess(src, out, case, cat, out / "core")
                    assert gate == read(work / "binding_gate.json")
                    mismatch = gate["issues"]
                else:
                    assert not h["passed"]
                if h.get("events"):
                    assert read(work / "equivalent.json")["same"] and all(
                        q["expanded"] for q in h["events"]
                    )
                    events += len(h["events"])
                if (d / "advice.json").exists():
                    assert check(read(d / "advice.json")["plan"], work, response(src, n)) == read(
                        d / "comparison.json"
                    )
                failure = "" if h["passed"] else ev.get("failure_stage") or "generation"
                details.append(
                    dict(
                        task=t,
                        arm=arm,
                        n=n,
                        deck=bool(h["deck"]),
                        change=changes(hist[n - 2]["deck"], h["deck"]) if n > 1 else "",
                        passed=h["passed"],
                        value=ev.get("measured"),
                        failure=failure,
                        conflicts="|".join(mismatch),
                        events=len(h.get("events", [])),
                        sizing=(d / "advice.json").exists(),
                        dc_hint="OUT lacks a DC return" in h["feedback"],
                        feedback=h["feedback"][:650],
                    )
                )
            effective = rec["effective"]
            if arm in ("full", "pure"):
                shipping.append(
                    dict(
                        task=t,
                        arm=arm,
                        effective=effective,
                        core=effective and gate.get("core", False),
                        delivery=effective and bool(gate.get("delivery")),
                        binding=gate.get("binding", "no_deck"),
                        issues="|".join(gate.get("issues", [])),
                        before=gate.get("before"),
                        after=gate.get("after"),
                        sources=" ".join(x["source"] for x in gate.get("mapping", [])),
                    )
                )
            trials.append(
                dict(
                    **rec,
                    first=bool(hist and hist[0]["passed"]),
                    failure=failure,
                    events=events,
                    prep=len(prep),
                    paid_calls=len(spend),
                    **stats(prep + gen),
                )
            )
    summary = []
    endpoints = []
    for a in p["arms"]:
        items = [x for x in trials if x["arm"] == a]
        num = len(items)
        assert num == len(p["tasks"])
        total = lambda k: round(sum(i[k] for i in items), 8)
        s = total("effective")
        cost = total("cny")
        planning = round(
            sum(x["cny"] for x in stages if x["arm"] == a and x["stage"] == "preparation"), 8
        )
        summary.append(
            dict(
                arm=a,
                n=num,
                passed=total("passed"),
                effective=s,
                first=total("first"),
                calls=total("calls"),
                paid_calls=total("paid_calls"),
                generations=total("generations"),
                tokens=total("tokens"),
                prep_cny=planning,
                cny=cost,
                per_success=round(cost / s, 8) if s else None,
                nocache_per_success=round(total("nocache") / s, 8) if s else None,
                median_api_s=median(x["seconds"] for x in items),
                cell_calls=total("events"),
            )
        )
        if a in ("full", "pure"):
            ships = [x for x in shipping if x["arm"] == a]
            q = sum(i["delivery"] for i in ships)
            endpoints.append(
                dict(
                    arm=a,
                    n=num,
                    effective=s,
                    core=sum(i["core"] for i in ships),
                    delivery=q,
                    per_delivery=round(cost / q, 8) if q else None,
                )
            )
    for key, source, others in [
        ("effective", trials, p["arms"][1:]),
        ("core", shipping, ["pure"]),
        ("delivery", shipping, ["pure"]),
    ]:
        lookup = {(x["task"], x["arm"]): int(x[key]) for x in source}
        for a in others:
            pairs = [(t, 100 * (lookup[t, "full"] - lookup[t, a])) for t in p["tasks"]]
            b = bootstrap(pairs)
            n = b["better"] + b["worse"]
            exact = min(1, 2 * sum(comb(n, k) for k in range(min(b["better"], b["worse"]) + 1)) / 2**n)
            comparisons.append(
                dict(
                    metric=key,
                    other=a,
                    **b,
                    exact_two_sided=exact,
                    full_only=" ".join(t for t, d in pairs if d > 0),
                    other_only=" ".join(t for t, d in pairs if d < 0),
                )
            )
    for label, rows in [
        ("summary", summary),
        ("endpoints", endpoints),
        ("calls", calls),
        ("trials", trials),
        ("attempts", details),
        ("delivery", shipping),
        ("contrasts", comparisons),
        ("control", shared),
        ("stages", stages),
        ("selections", selections),
    ]:
        if rows:
            table(dest / (label + ".csv"), rows)
    report = dict(
        batch=batch,
        actual=stats(calls),
        trials=len(trials),
        attempts=len(details),
        resimulated=sum(x["deck"] for x in details),
        verified_control_prompts=len(shared),
        dc_hints=sum(x["dc_hint"] for x in details),
        sizing_notes=sum(x["sizing"] for x in details),
        effective_exclusions=sum(r["passed"] and not r["effective"] for r in trials),
    )
    save(dest / "report.json", report)
    print(report)


if __name__ == "__main__":
    audit(*sys.argv[1:])
