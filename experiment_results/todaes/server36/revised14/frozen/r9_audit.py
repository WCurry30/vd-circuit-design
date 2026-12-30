"""Independent replay. Attribute every response to the earliest matching archive, including the pilot."""

import sys
from collections import Counter
from r8_run import ROOT, CASES, OUT, read, save
from r9_run import config
from r6_run import result, assess, Catalog, LIMITS
from r7_run import names
from r6_names import equivalent
from r6_audit import ledger, stats, changes
from r2_common import table, score2, statements
from r8_rules import rail_plan
from r6_feedback import dc


def origin(path):
    direct = path
    seen = set()
    for _ in range(12):
        assert path not in seen
        seen.add(path)
        if not (path / "origin.json").is_file():
            break
        o = read(path / "origin.json")
        if not o["reused"]:
            break
        path = OUT / o["path"]
        assert path.resolve().is_relative_to(OUT.resolve()) and "held" not in str(path)
        for name in ("request.json", "response.json", "meter.json", "timing.json"):
            assert read(direct / name) == read(path / name), str(path)
    else:
        raise AssertionError("cycle")
    return path


def classify(before, after):
    if not before or not after:
        return "generation"
    same = equivalent(before, after)
    if same and any(same):
        return "interface"
    try:
        aa, bb = map(statements, (before, after))
    except ValueError:
        return "parse"
    if sorted(aa) == sorted(bb):
        return "format"

    def key(r):
        n = {"Q": 3, "M": 4, "X": 5}.get(r[0][0], 2)
        return (r[0][0], *r[1 : n + 1])

    if Counter(map(key, aa)) == Counter(map(key, bb)):
        return "electrical_or_model"
    return "wiring_or_mixed"


def power(src, folder, case):
    if not (src / "plan.json").exists():
        return dict(planned=[], actual=[], rail_status="no_plan", supplied=[], conditions=[])
    p = rail_plan(read(src / "plan.json"), case["user_requirement"])
    assert p == read(src / "rail_policy.json")
    v = {}
    conditions = []
    if (folder / "normalization.json").exists():
        try:
            for d in statements(read(folder / "normalization.json")["normalized"]):
                if d[0][0] == "V" and d[2] == "0" and d[1] in ["VCC", "VEE", "VDD", "VSS"]:
                    v[d[0]] = dc(d)
        except (IndexError, ValueError):
            v = {}
    for ch in case["checks"]:
        override = ch.get("condition", {}).get("dc_sources", {})
        conditions.append({k: override.get(k, x) for k, x in v.items()})
    levels = sorted({val for q in conditions for val in q.values()})
    status = (
        "no_fixed_literal"
        if not p["planned"]
        else "unknown"
        if not levels
        else "conflict"
        if set(p["planned"]) - set(levels)
        else "covered"
    )
    return dict(planned=p["planned"], actual=levels, rail_status=status, supplied=v, conditions=conditions)


def verify(k, output):
    job = "held" if output.startswith("held") else "main"
    root = ROOT / job / k
    cfg = config(job, k)
    dest = ROOT / output / k
    dest.mkdir(parents=True)
    cat = Catalog()
    cost = ledger(root, cfg)
    trials = []
    gates = []
    details = []
    selections = []
    pairs = []
    calls = []
    origins = set()
    for c in cost:
        d = root / c["path"]
        orig = origin(d)
        resp = read(d / "response.json")
        assert resp["id"] not in origins and c["live"]
        origins.add(resp["id"])
        origin_type = (
            "historic"
            if not orig.is_relative_to(ROOT)
            else "pilot"
            if orig.is_relative_to(ROOT / "pilot")
            else "live"
        )
        if orig != d:
            assert any(
                (OUT / q / c["path"]) == OUT / read(d / "origin.json")["path"]
                for q in cfg["origins"][c["task"]]
            )
        calls.append(dict(k=k, source=origin_type, original=str(orig.relative_to(OUT)), **c))
    for t in cfg["tasks"]:
        case = CASES[t]
        first = root / t / "full/generation_1/request.json"
        records = read(root / t / "records.json")
        assert len(records) == 5
        for a in cfg["orders"][t]:
            src = root / t / a
            rec = read(src / "result.json")
            h = read(src / "history.json")
            assert rec in records and rec == result(t, a, h, rec["error"])
            assert (
                not any(x["passed"] for x in h[:-1])
                and len(h) <= 3
                and (len(h) == 3 or rec["passed"] or rec["error"])
            )
            direct = [c for c in calls if c["task"] == t and c["arm"] == a]
            gen = [c for c in direct if c["stage"] == "generation"]
            prep = [c for c in direct if c["stage"] == "planning"]
            assert len(gen) == len(h) and len(prep) <= LIMITS[a][0]
            if a == "equal_call":
                prep = [
                    c for c in calls if c["task"] == t and c["arm"] == "full" and c["stage"] == "planning"
                ]
                if first.exists():
                    for name in ("plan", "bindings", "retrieved", "rail_policy"):
                        assert read(src / (name + ".json")) == read(root / t / "full" / (name + ".json"))
                    assert gen
                else:
                    assert not gen
            if a in ("full", "equal_call"):
                assert len(prep) == 3
            if a == "pure":
                assert 1 <= len(prep) <= 4
            if a == "feedback":
                assert not prep
            if a == "reuse":
                assert len(prep) == 1
            gate = {}
            work = src / "attempt_0"
            failure = rec["error"]
            events = 0
            issues = []
            missing = []
            nparts = 0
            if a in ("pure", "full") and (src / "plan.json").exists():
                data = read(src / "retrieved.json")
                for c in read(src / "plan.json")["components"]:
                    uid = c["uid"]
                    part = data.get(uid) or {}
                    nparts += 1
                    if not part:
                        missing.append(uid)
                    selections.append(
                        dict(
                            k=k,
                            t=t,
                            arm=a,
                            uid=uid,
                            q=c["search_query"],
                            lib=part.get("lib_id"),
                            role_only=bool(part.get("role_only")),
                        )
                    )
            for n, x in enumerate(h, 1):
                d = src / f"generation_{n}"
                req = read(d / "request.json")
                work = src / f"attempt_{n}"
                gate = {}
                alias = {}
                refs = {}
                ev = {}
                assert req["seed"] == cfg["seeds"][t] + n - 1 + (
                    cfg["control_offset"][t] if a == "equal_call" else 0
                )
                if a == "equal_call":
                    assert req == dict(read(first), seed=req["seed"]) and not any(
                        (d / f).exists() for f in ["diagnostics.json", "advice.json", "rc_advice.json"]
                    )
                    assert read(d / "response.json")["id"] != read(first.parent / "response.json")["id"]
                    pairs.append(
                        dict(
                            k=k,
                            t=t,
                            n=n,
                            seed=req["seed"],
                            same_prompt=True,
                            distinct_response=True,
                            passed=x["passed"],
                        )
                    )
                if a in ("feedback", "reuse"):
                    assert "circuit = Circuit('design')" in req["messages"][1]["content"]
                if x["deck"]:
                    out = dest / "simulation" / t / a / work.name
                    ev = score2(x["deck"], case, out)
                    old = read(work / "score.json")
                    assert ev["passed"] == x["passed"] == old["passed"] and ev.get("measured") == old.get(
                        "measured"
                    )
                    meta = read(out / "normalization.json")
                    assert meta == read(work / "normalization.json")
                    alias = meta["net_aliases"]
                    refs = meta["renamed"]
                    gate = assess(src, out, case, cat, out / "core")
                    assert gate == read(work / "binding_gate.json")
                    if (work / "evaluation/joint_evaluation.json").exists():
                        for key in ["structure", "passed"]:
                            assert (
                                read(work / "evaluation/joint_evaluation.json")[key]
                                == read(out / "evaluation/joint_evaluation.json")[key]
                            )
                else:
                    assert not x["passed"]
                if x.get("events"):
                    assert read(work / "equivalent.json")["same"] and all(q["expanded"] for q in x["events"])
                    events += len(x["events"])
                failure = "" if x["passed"] else ev.get("failure_stage") or "generation"
                detail = x.get("feedback") or ev.get("detail") or ""
                if not x["deck"]:
                    issues.append(detail[:130])
                details.append(
                    dict(
                        k=k,
                        t=t,
                        arm=a,
                        n=n,
                        deck=bool(x["deck"]),
                        passed=x["passed"],
                        failure=failure,
                        reason=detail[:240],
                        measured=ev.get("measured"),
                        aliases=alias,
                        refs=refs,
                        events=len(x.get("events", [])),
                        change=changes(h[n - 2]["deck"], x["deck"]) if n > 1 else "",
                        category=classify(h[n - 2]["deck"], x["deck"]) if n > 1 else "",
                    )
                )
            filt = rec["effective"] and not names(h)
            ok = rec["effective"]
            complete = nparts > 0 and not missing
            if a in ("pure", "full"):
                gates.append(
                    dict(
                        k=k,
                        t=t,
                        arm=a,
                        effective=ok,
                        complete=complete,
                        complete_pass=complete and ok,
                        missing=missing,
                        core=bool(ok and gate.get("core")),
                        strict=bool(ok and gate.get("delivery")),
                        binding=gate.get("binding", "no_deck"),
                        issues=gate.get("issues", []),
                        before=gate.get("before"),
                        after=gate.get("after"),
                        **power(src, work, case),
                    )
                )
            standalone = prep + gen
            trials.append(
                dict(
                    k=k,
                    t=t,
                    **rec,
                    first=bool(h and h[0]["passed"]),
                    filtered=filt,
                    recovery=classify(h[0]["deck"], h[-1]["deck"]) if rec["passed"] and len(h) > 1 else "",
                    failure=failure,
                    events=events,
                    issues=" | ".join(issues),
                    prep=len(prep),
                    prep_cny=stats(prep)["cny"],
                    gen_cny=stats(gen)["cny"],
                    gen_tokens=stats(gen)["tokens"],
                    historic=sum(c["source"] == "historic" for c in standalone),
                    **stats(standalone),
                )
            )
    assert len(trials) == 5 * len(cfg["tasks"]) and len(gates) == 2 * len(cfg["tasks"])
    for name, rows in [
        ("trials", trials),
        ("delivery", gates),
        ("calls", calls),
        ("steps", details),
        ("control", pairs),
        ("selections", selections),
    ]:
        table(dest / (name + ".csv"), rows)
    info = dict(
        trials=len(trials),
        decks=sum(r["deck"] for r in details),
        control=len(pairs),
        paid=stats([c for c in calls if c["source"] != "historic"]),
        historic=stats([c for c in calls if c["source"] == "historic"]),
    )
    save(dest / "done.json", info)
    print(k, info, flush=True)


if __name__ == "__main__":
    for k in sys.argv[2:]:
        verify(k, sys.argv[1])
