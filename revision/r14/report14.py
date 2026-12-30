"""Offline diagnostics using the original KiCad pin checks and terminal classification."""

from summary14 import read, load, write, compare
from diagnose11 import flags, check_xml
from collections import Counter
from pathlib import Path
import json, sys


def run(base, out):
    out.mkdir()
    trials = load(base / "unified/trials.csv")
    ds = {r["trial_id"]: r for r in load(base / "unified/delivery.csv")}
    cases = load(base / "qualify/sources.csv")
    stratum = {r["task"]: r["stratum"] for r in cases}
    dups = {r["trial_id"] for r in read(base / "held_audit/duplicates.json") if r["passed"]}
    reasons = []
    maps = []
    bytask = []
    slices = []
    contrasts = []
    cost = []
    plan = []
    for x in cases:
        t = x["task"]
        d = base / "held/1" / t / "full"
        dec = read(d / "decision.json") if (d / "decision.json").exists() else {}
        plan.append(
            dict(
                task=t,
                selected=dec.get("new"),
                initial=dec.get("old"),
                switched=int(dec.get("new") != dec.get("old")),
                reason=dec.get("reason"),
                reports=json.dumps(dec.get("reports")),
            )
        )
        cost.append(
            dict(
                topology=x["topology"],
                task=t,
                new_topology=int(int(t[-2:]) % 2),
                rules=0,
                templates=0,
                examples=0,
                mappings=0,
                aliases=0,
                calculator=0,
                public_scope=int(int(t[-2:]) % 2),
                structural_predicate=int(int(t[-2:]) % 2),
                requirements=1,
                conditions=x["conditions"],
                positive=1,
                negative=2,
                human_build_hours="",
                human_debug_hours="",
                human_review_hours="",
                measurement="agent prepared; person-hours not measured",
            )
        )
        group = [r for r in trials if r["task"] == t]
        assert len(group) == 5
        bytask.append(
            dict(
                task=t,
                stratum=stratum[t],
                topology=x["topology"],
                **{r["arm"]: r["effective"] for r in group},
                **{
                    r["arm"] + "_" + key: ds[r["trial_id"]][key]
                    for r in sorted(group, key=lambda s: s["arm"])
                    if r["trial_id"] in ds
                    for key in ["core", "strict", "all_strict"]
                },
            )
        )
    for r in trials:
        tid = r["trial_id"]
        d = base / tid
        h = read(d / "history.json")
        w = d / f"attempt_{len(h)}"
        row = (
            flags(w, h[-1])
            if h
            else dict(contract=0, interface=0, structure=0, checks="[]", device_rows="[]", detail=r["error"])
        )
        label = (
            "pass"
            if int(r["effective"])
            else "reference_only"
            if int(r["passed"])
            else "selection"
            if not h
            else "execution"
            if not h[-1]["deck"]
            else "contract"
            if row["contract"]
            else "interface"
            if row["interface"]
            else "structure"
            if row["structure"]
            else "syntax_sim"
            if r["failure"] in ("simulation", "parse")
            else "electrical"
        )
        reasons.append(
            dict(trial_id=tid, task=r["task"], arm=r["arm"], stage=r["failure"], label=label, **row)
        )
        r["unambiguous"] = int(int(r["effective"]) and tid not in dups)
        r.update(k=1, t=r["task"])
        if tid not in ds:
            continue
        g = ds[tid]
        gate = read(w / "binding_gate.json") if h and h[-1]["deck"] else {}
        counts = Counter(m["source"] for m in gate.get("mapping", []))
        pins = parts = rails = 0
        delta = ""
        before = gate.get("before", [])
        after = gate.get("after", [])
        if int(g["core"]):
            pins, parts, rails = check_xml(w / "core")
            alt = base / "held_audit/1/simulation" / r["task"] / r["arm"] / w.name / "core"
            assert (pins, parts, rails) == check_xml(alt)
            assert (
                len(before)
                == len(after)
                == len(read(base / "qualify/requirements.json")[r["task"]]["checks"])
            )
            delta = max(abs(b - a) for b, a in zip(before, after))
            assert delta < 1e-6
        g["direct_only"] = int(
            bool(int(g["all_strict"]) and not counts["unique_unused"] and not counts["generic_copy"])
        )
        maps.append(
            dict(
                trial_id=tid,
                pins=pins,
                parts=parts,
                fixture_rails=rails,
                inferred=counts["unique_unused"],
                generic=counts["generic_copy"],
                direct_only=g["direct_only"],
                max_delta=delta,
                core=g["core"],
                strict=g["strict"],
                all_strict=g["all_strict"],
                issues=g["issues"],
                missing=g["missing"],
                before=before,
                after=after,
            )
        )
    for a in ["full", "pure", "feedback", "reuse", "equal_call"]:
        for layer in ["all", *sorted(set(stratum.values()))]:
            sub = [r for r in trials if r["arm"] == a and (layer == "all" or stratum[r["task"]] == layer)]
            slices.append(
                dict(
                    arm=a,
                    stratum=layer,
                    n=len(sub),
                    **{
                        key: sum(int(x[key]) for x in sub)
                        for key in ["first", "passed", "effective", "filtered", "unambiguous"]
                    },
                    cost=round(sum(float(x["cny"]) for x in sub), 8),
                )
            )
        if a != "full":
            contrasts.append(compare(trials, "unambiguous", a))
    for name, data in [
        ("human_cost", cost),
        ("decisions", plan),
        ("terminal", reasons),
        ("mapping", maps),
        ("by_task", bytask),
        ("strata", slices),
        ("duplicates_sensitivity", contrasts),
    ]:
        write(out / (name + ".csv"), data)
    print(
        "verified pairs", sum(int(x["core"]) for x in maps), "pin connections", sum(x["pins"] for x in maps)
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
