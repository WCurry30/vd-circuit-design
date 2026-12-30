"""Recompute all sent prompts, bills, exclusions and electrical scores."""

import csv, sys
from r7_run import R7, SRC, R6, CASES, read, save, score2, Catalog, assess, result, names, TASKS
from r6_audit import ledger, stats, changes
from r2_common import table
from paired_stats import bootstrap
from r6c_paths import path_notes
from r2_common import statements


def load(p):
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def run(stage):
    cfg = read(R7 / "design.json")
    root = R7 / stage
    assert (root / "complete.json").exists()
    out = root / "audit"
    out.mkdir()
    cat = Catalog()
    rows = []
    calls = []
    summaries = []
    details = []
    ships = []
    pairs = []
    base = load(R6 / "results/calls.csv")
    modes = cfg["arms"][stage]
    for mode in modes:
        loc = root / mode
        tasks = sorted(f.name for f in loc.glob("eda_*"))
        assert tasks == (
            TASKS if stage != "paths" else sorted(set(x["task"] for x in cfg["diagnostics"]))
        )
        cost = ledger(loc, dict(tasks=tasks, cap=cfg["caps"][stage] // 2))
        calls.extend(dict(condition=mode, **m) for m in cost)
        for f in sorted(loc.glob("*/*/result.json")):
            src = f.parent
            arm = src.name
            t = src.parent.name
            rec = read(f)
            h = read(src / "history.json")
            case = CASES[t]
            bills = [c for c in cost if c["task"] == t and c["arm"] == arm]
            prep = [c for c in bills if c["stage"] == "planning"]
            gen = [c for c in bills if c["stage"] == "generation"]
            assert len(gen) == (1 if stage == "paths" else len(h))
            assert not any(x["passed"] for x in h[:-1])
            assert len(h) <= 3 and (len(h) == 3 or rec["passed"] or rec["error"] or stage == "paths")
            assert result(t, arm, h, rec["error"])["effective"] == rec["effective"] and rec[
                "filtered"
            ] == (rec["effective"] and not names(h))
            if stage == "text":
                assert read(src / "generation_1/request.json") == read(
                    R7 / "targets" / t / (mode + ".json")
                ) and read(src / "bindings.json") == read(SRC / t / "full/bindings.json")
                assert read(src / "retrieved.json") == read(SRC / t / "full/retrieved.json")
                prep = [
                    dict(
                        tokens=int(x["tokens"]),
                        cny=float(x["cny"]),
                        nocache=float(x["nocache"]),
                        seconds=float(x["seconds"]),
                    )
                    for x in base
                    if x["task"] == t and x["arm"] == "full" and x["stage"] == "planning"
                ]
                assert len(prep) == 3
            elif stage == "paths":
                old = read(SRC / t / arm / "generation_2/request.json")
                q = next(q for q in cfg["diagnostics"] if q["task"] == t and q["arm"] == arm)
                if mode == "new":
                    old["messages"][-1]["content"] += (
                        "\nRepair diagnostics from port connectivity:\n" + "\n".join(q["notes"].values())
                    )
                assert (
                    read(src / "generation_1/request.json") == old
                    and h[0] == read(SRC / t / arm / "history.json")[0]
                )
            else:
                assert (arm == "full" and len(prep) == 3) or (arm == "pure" and 1 <= len(prep) <= 4)
            gate = {}
            reason = rec["error"]
            y = None
            for j, x in enumerate(h[-1:] if stage == "paths" else h, 1):
                work = src / f"attempt_{j}"
                req = read(src / f"generation_{j}/request.json")
                notes = []
                reason = ""
                y = None
                gate = {}
                if stage != "paths":
                    assert req["seed"] == cfg["seeds"][stage][t] + j - 1
                if stage == "text":
                    summary = read(SRC / t / "full/candidates.json")["summary"]
                    assert (summary in req["messages"][-1]["content"]) == (mode == "keep")
                if x["deck"]:
                    dest = out / "simulation" / mode / t / arm / work.name
                    ev = score2(x["deck"], case, dest)
                    prior = read(work / "score.json")
                    y = ev.get("measured")
                    assert y == prior.get("measured") and ev["passed"] == prior["passed"] == x["passed"]
                    reason = (ev.get("detail") or "")[:180] if not x["passed"] else ""
                    try:
                        notes = list(
                            path_notes(statements(read(dest / "normalization.json")["normalized"]), case)
                        )
                    except ValueError:
                        notes = ["parse"]
                    if stage != "paths":
                        gate = assess(src, dest, case, cat, dest / "core")
                        assert gate == read(work / "binding_gate.json")
                else:
                    reason = "generation"
                prior_i = 0 if stage == "paths" else j - 2
                details.append(
                    dict(
                        condition=mode,
                        task=t,
                        arm=arm,
                        n=j,
                        passed=x["passed"],
                        measured=y,
                        notes=" ".join(notes),
                        change=changes(h[prior_i]["deck"], x["deck"]) if prior_i >= 0 else "",
                        reason=reason,
                    )
                )
            if stage != "paths":
                ships.append(
                    dict(
                        condition=mode,
                        task=t,
                        core=bool(rec["effective"] and gate.get("core")),
                        strict=bool(rec["effective"] and gate.get("delivery")),
                        binding=gate.get("binding", ""),
                        issues=" ".join(gate.get("issues", [])),
                        sources=" ".join(x["source"] for x in gate.get("mapping", [])),
                        before=gate.get("before"),
                        after=gate.get("after"),
                    )
                )
            rows.append(
                dict(
                    condition=mode,
                    task=t,
                    arm=arm,
                    first=int(rec["first"]),
                    effective=int(rec["effective"]),
                    filtered=int(rec["filtered"]),
                    generations=len(gen),
                    prep=stats(prep)["cny"],
                    first_input=gen[0]["input"] if gen else 0,
                    first_cost=gen[0]["cny"] if gen else 0,
                    measured=y,
                    reason=reason,
                    **stats(prep + gen),
                )
            )
        group = [x for x in rows if x["condition"] == mode]

        def total(k):
            return round(sum(x[k] for x in group), 8)

        assert len(group) == (4 if stage == "paths" else 8)
        n = total("effective")
        amt = total("cny")
        summaries.append(
            dict(
                mode=mode,
                n=len(group),
                first=total("first"),
                effective=n,
                filtered=total("filtered"),
                first_input=total("first_input"),
                prep=total("prep"),
                first_cost=total("first_cost"),
                generations=total("generations"),
                tokens=total("tokens"),
                cny=amt,
                per_success=round(amt / n, 8) if n else None,
                nocache=total("nocache"),
                core=sum(x["core"] for x in ships if x["condition"] == mode),
                strict=sum(x["strict"] for x in ships if x["condition"] == mode),
            )
        )
    l, r = summaries
    if stage != "paths":
        for key in ("first", "effective", "filtered"):
            values = {(x["condition"], x["task"]): x[key] for x in rows}
            pairs.append(
                dict(
                    metric=key,
                    left=modes[0],
                    right=modes[1],
                    **bootstrap([(t, 100 * (values[modes[0], t] - values[modes[1], t])) for t in TASKS]),
                )
            )
    for label, data in [
        ("summary", summaries),
        ("attempts", details),
        ("trials", rows),
        ("calls", calls),
        ("delivery", ships),
        ("contrasts", pairs),
    ]:
        if data:
            table(out / (label + ".csv"), data)
    report = dict(
        actual=stats(calls),
        trials=len(rows),
        resimulated=sum(x["reason"] != "generation" for x in details),
    )
    assert report["actual"]["calls"] <= cfg["caps"][stage]
    if stage == "text":
        drop = all(r[k] >= l[k] for k in ("first", "effective", "filtered")) and r["cny"] < l["cny"]
        save(
            R7 / "decision.json",
            dict(selected="omit" if drop else "keep", compared=summaries, rule=cfg["choice"]),
        )
    if stage.startswith("repeat"):
        ratio = l["per_success"] / r["per_success"] if l["effective"] and r["effective"] else None
        report.update(
            ratio=ratio,
            release=bool(
                ratio and ratio <= 1.5 and l["effective"] >= 6 and l["filtered"] >= r["filtered"]
            ),
        )
    save(out / "report.json", report)
    print(report)


if __name__ == "__main__":
    run(sys.argv[1])
