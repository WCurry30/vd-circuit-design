"""Separate permissive-BOM probe. Only unambiguous zero counts can be non-installed items."""

import sys, re
from r8_run import OUT, read, save, run_task, REQUEST
from r9_summary import load, write
import r3_paired, pure_binding, r8_cache
from r6_audit import ledger
from r6_run import result, CASES
from r2_common import score2
from r3_paired import normalize_plan, parse, CircuitPlannerFinal, count_status

base = OUT / "revised11"
root = base / "quantity"


def empty(x):
    return isinstance(x, dict) and type(x.get("quantity")) in (str, int) and str(x["quantity"]) == "0"


def active(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("components"), list)
        or not any(map(empty, data["components"]))
    ):
        return data
    omit = [x for x in data["components"] if empty(x)]
    retain = [x for x in data["components"] if not empty(x)]
    normalize_plan(
        dict(data, components=[dict(x, quantity=1) if empty(x) else x for x in data["components"]])
    )
    if not all(
        isinstance(x.get("search_query"), str)
        and x["search_query"].strip()
        and re.fullmatch("[A-Za-z][A-Za-z0-9_]*", str(x.get("uid") or ""))
        for x in data["components"]
    ):
        raise ValueError("ambiguous identifiers")
    keys = {x["uid"].casefold() for x in data["components"]}
    if len(keys) != len(data["components"]):
        raise ValueError("ambiguous identifiers")
    return dict(data, components=retain, noninstalled=omit)


def adapt(data):
    return normalize_plan(active(data))


def screen():
    root.mkdir()
    log = []
    jobs = []
    planner = CircuitPlannerFinal.__new__(CircuitPlannerFinal)
    assert pure_binding.normalize_plan is normalize_plan
    item = dict(uid="ItemA", search_query="IC", quantity=0)
    ok = dict(uid="ItemB", search_query="capacitor", quantity="2")
    for z in [0, "0"]:
        assert len(adapt(dict(components=[dict(item, quantity=z), ok]))["components"]) == 2
    for cases in [
        [item],
        [item, dict(ok, uid="itema")],
        [item, dict(ok, uid="ItemA")],
        [dict(item, search_query=""), ok],
    ] + [[dict(item, quantity=v), ok] for v in (0.0, False, "-1", -1, 101, "", None)]:
        try:
            adapt(dict(components=cases))
        except ValueError:
            continue
        raise AssertionError(cases)
    for r in load(base / "unified/calls.csv"):
        if (
            r["stage"] != "planning"
            or r["arm"] not in ("full", "pure")
            or (r["arm"] == "full" and r["ordinal"] == "1")
        ):
            continue
        d = base / r["path"]
        raw = read(d / "response.json")["choices"][0]["message"]["content"]
        tid = r["trial_id"]
        try:
            data = parse(planner._clean_and_repair_json(raw.strip()) if r["arm"] == "full" else raw)
        except (TypeError, ValueError):
            assert not re.search(r'"quantity"\s*:\s*"?0', raw)
            continue
        cs = data.get("components") if isinstance(data, dict) else None
        z = [c for c in cs if empty(c)] if isinstance(cs, list) else []
        if z:
            assert r["arm"] == "full" and not read(base / tid / "history.json")
            try:
                normalize_plan(data)
            except ValueError as e:
                assert str(e) == "invalid component quantity"
            else:
                raise AssertionError("unexpected existing acceptance")
            modified = adapt(data)
            assert not any(count_status(c)[1] for c in modified["components"])
            jobs.append(tid)
        log.append(
            dict(
                trial_id=tid,
                ordinal=r["ordinal"],
                response_id=r["response_id"],
                components=len(cs) if isinstance(cs, list) else "",
                zero=len(z),
                uids=",".join(x["uid"] for x in z),
            )
        )
    write(root / "screen.csv", log)
    assert len(set(jobs)) == 1 and len(jobs) == 2
    save(
        root / "policy.json",
        dict(
            source=jobs[0],
            max_new=6,
            arms=["full", "equal_call"],
            rule="Preserve explicit zero rows as noninstalled before BOM normalization. Validate all other entries; retain original scoring and all declaration history. No changes to other plans, selection or stopping. Secondary development probe; do not merge into first comparison.",
        ),
    )
    print(len(log), jobs)


def run():
    policy = read(root / "policy.json")
    _, k, t, _ = policy["source"].split("/")
    p = read(base / "protocol.json")["blocks"][k]
    arms = policy["arms"]
    assert REQUEST == "deepseek-ai/DeepSeek-V4-Flash" and not (base / "STOP").exists()
    p["orders"][t] = [a for a in p["orders"][t] if a in arms]
    p["origins"][t] = ["revised11/main/" + k]
    p["tasks"] = [t]
    restore = r8_cache.restored

    def guarded(meter, folder, row, req):
        assert row["arm"] in arms and row["task"] == t and not (base / "STOP").exists()
        meter.read_only = row["stage"] == "planning"
        cached = restore(meter, folder, row, req)
        if cached is None:
            assert row["stage"] == "generation" and 1 <= row["ordinal"] <= 3
        return cached

    # These two arms have no filter route. Keep the public repair code shared with R11.
    sys.argv = ["run11", "main"]
    import run11

    r3_paired.normalize_plan = pure_binding.normalize_plan = adapt
    run11.r6_run.advice = run11.guidance
    run11.EXPERTS["filter"] = run11.Filter
    r8_cache.ROOT = base
    r8_cache.restored = guarded
    work = root / "trials"
    work.mkdir()
    run_task(work, p, t)
    calls = ledger(work, p)
    live = [x for x in calls if x["stage"] == "generation"]
    assert len(live) <= policy["max_new"]
    write(root / "calls.csv", calls)
    stats = []
    for a in arms:
        d = work / t / a
        h = read(d / "history.json")
        assert h and len(h) <= 3 and not any(x["passed"] for x in h[:-1])
        assert read(d / "result.json") == result(t, a, h, "")
        assert (
            read(d / "plan.json") == read(work / t / "full/plan.json")
            and len(read(d / "plan.json")["noninstalled"]) == 1
        )
        first = read(work / t / "full/generation_1/request.json")
        for i, x in enumerate(h, 1):
            req = read(d / f"generation_{i}/request.json")
            assert req["seed"] == p["seeds"][t] + i - 1 + (p["control_offset"][t] if a == "equal_call" else 0)
            if a == "equal_call":
                assert req == dict(first, seed=req["seed"])
            if x["deck"]:
                ev = score2(x["deck"], CASES[t], root / "recheck" / a / str(i))
                assert ev["passed"] == x["passed"] and ev.get("measured") == read(
                    d / f"attempt_{i}/score.json"
                ).get("measured")
        stats.append(
            dict(
                trial_id=f"main/{k}/{t}/{a}",
                effective=int(read(d / "result.json")["effective"]),
                generations=len(h),
                paid=round(sum(c["cny"] for c in live if c["arm"] == a), 8),
                core=int(read(d / f"attempt_{len(h)}/binding_gate.json")["core"])
                if a == "full" and h[-1]["deck"]
                else "",
            )
        )
    write(root / "probe.csv", stats)
    print(stats)


if __name__ == "__main__":
    if sys.argv[1:] == ["screen"]:
        screen()
    elif sys.argv[1:] == ["run"]:
        run()
