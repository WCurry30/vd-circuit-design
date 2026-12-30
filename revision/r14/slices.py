"""Post-hoc decomposition. Select by protocol and trigger, never by outcome."""

import sys
from pathlib import Path
from collections import Counter
from probe import load, read, write, rows
from r9_summary import compare


def main(b, out):
    out.mkdir()

    def index(path):
        return {x["trial_id"]: x for x in load(b / path)}

    old, cur = [index(name + "/trials.csv") for name in ["previous", "unified"]]
    g0, g1 = [index(name + "/delivery.csv") for name in ["previous", "unified"]]
    tags0 = index("previous/terminal.csv")
    tags1 = index("diagnostics/terminal.csv")
    sel = read(b / "selection.json")
    d = index("unified/delta.csv")
    assert old.keys() == cur.keys() and sel.keys() == d.keys() and g0.keys() == g1.keys()
    assert all(g0[t]["complete"] == g1[t]["complete"] for t in g0)
    changes = []
    summary = []
    comparisons = []
    lineage = []
    module = []
    evolution = []
    for tid, info in sel.items():
        use = [read(f) for f in sorted((b / tid).glob("generation_*/loop_notes.json"))]
        assert bool(use) == (info["reason"] == "loop")
        if info["reason"] == "loop":
            f = b / tid
            n = info["start"]
            flags = read(f / f"generation_{n}/loop_notes.json")
            final = read(f / "history.json")
            for i, x in enumerate(final[n - 1 :], n):
                meta = f / f"attempt_{i}/normalization.json"
                from upgrade import loop_notes

                note = (
                    loop_notes(
                        rows(read(meta)["normalized"]),
                        read(b / "inputs/cases.json")[old[tid]["task"]]["user_requirement"],
                    )
                    if meta.exists()
                    else None
                )
                evolution.append(
                    dict(
                        trial_id=tid,
                        n=i,
                        original_flags=",".join(flags),
                        observed=",".join(note) if note is not None else "no_deck",
                        same_flag=int(bool(set(flags) & set(note))) if note is not None else "",
                        passed=x["passed"],
                    )
                )
        changes.append(
            dict(
                **d[tid],
                arm=old[tid]["arm"],
                old_category=tags0[tid]["result"],
                new_category=tags1[tid]["result"],
                old_detail=tags0[tid]["detail"],
                new_detail=tags1[tid]["detail"],
            )
        )
    for version, modules in [
        ("r9", ()),
        ("template_only", ("template",)),
        ("loop_only", ("loop",)),
        ("both", ("template", "loop")),
    ]:
        sample = []
        for tid in sorted(old):
            use = sel.get(tid, {}).get("reason") in modules
            tr = (cur if use else old)[tid]
            gate = (g1 if use else g0).get(tid)
            y = dict(
                version=version,
                trial_id=tid,
                origin="revised10" if use else "revised9",
                arm=tr["arm"],
                k=tr["repeat"],
                t=tr["task"],
                **{
                    x: int(tr[x])
                    for x in ("first", "effective", "filtered", "tokens", "generations", "calls")
                },
                cny=float(tr["cny"]),
                nocache=float(tr["nocache"]),
                **{
                    x: int(gate[x]) if gate else "" for x in ("core", "complete_pass", "strict", "all_strict")
                },
            )
            sample.append(y)
            lineage.append(y)
        for a in ("full", "pure", "feedback", "reuse", "equal_call"):
            group = [x for x in sample if x["arm"] == a]
            assert len(group) == 60
            ok = sum(x["effective"] for x in group)
            cost = sum(x["cny"] for x in group)
            summary.append(
                dict(
                    version=version,
                    arm=a,
                    **{
                        x: sum(r[x] for r in group)
                        for x in ("first", "effective", "filtered", "generations", "calls", "tokens")
                    },
                    cost=round(cost, 8),
                    per_success=round(cost / ok, 8),
                    uncached_per_success=round(sum(r["nocache"] for r in group) / ok, 8),
                    **{
                        x: sum(r[x] for r in group) if a in ("full", "pure") else ""
                        for x in ("core", "complete_pass", "strict", "all_strict")
                    },
                )
            )
            if a != "full":
                for key in ["effective", "filtered", "core", "all_strict"] if a == "pure" else ["effective"]:
                    comparisons.append(
                        dict(
                            version=version,
                            **compare(
                                [dict(r, **{key: str(r[key])}) for r in sample if r["arm"] in ("full", a)],
                                key,
                                a,
                            ),
                        )
                    )
    for mod in ("template", "loop"):
        for a in ("full", "pure", "feedback", "reuse", "equal_call"):
            sub = [r for r in changes if r["trigger"] == mod and r["arm"] == a]
            if not sub:
                continue
            module.append(
                dict(
                    trigger=mod,
                    arm=a,
                    n=len(sub),
                    **{k: sum(int(r[k]) for r in sub) for k in ["before", "after", "new_calls"]},
                    gained=sum(r["after"] > r["before"] for r in sub),
                    lost=sum(r["after"] < r["before"] for r in sub),
                    cost_delta=round(sum(float(r["cost_after"]) - float(r["cost_before"]) for r in sub), 8),
                )
            )
    # Compare device counts at the same stage. A plan can legitimately omit supporting passives.
    parts = load(b / "previous/components.csv")
    evidence = []
    for pair in load(b / "pairs.csv"):
        tid = pair["full_trial_id"]
        defs = [x for x in parts if x["trial_id"] == tid]

        def counts(text):
            return Counter(x[0][0] for x in rows(text) if x[0] != "RLOAD" and x[0][0] in "RC")

        ref = Counter(x["lib"] for x in defs if x["lib"] in ("R", "C"))
        entry = dict(
            trial_id=tid,
            outcome=pair["outcome"],
            has_plan=int(bool(defs)),
            declared=len(defs),
            unresolved=sum(not x["lib"] for x in defs),
            planner_chars=len(pair["planner"]),
            plan_R=ref["R"],
            plan_C=ref["C"],
        )
        for a in ["full", "ac"]:
            for j in ["first", "final"]:
                key = a + "_" + j
                text = pair[key + "_deck"]
                m = counts(text)
                entry[key + "_R"] = m["R"] if text else ""
                entry[key + "_C"] = m["C"] if text else ""
                entry[key + "_matches_RC"] = int(m == ref) if text and defs else ""
        evidence.append(entry)
    for name, table in [
        ("versions", summary),
        ("contrasts", comparisons),
        ("lineage", lineage),
        ("modules", module),
        ("changes", changes),
        ("response_to_notes", evolution),
        ("passives", evidence),
    ]:
        write(out / (name + ".csv"), table)
    print(
        "modules",
        len(module),
        "versions",
        len(summary),
        "n",
        len(lineage),
        "notes",
        Counter(x["same_flag"] for x in evolution),
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
