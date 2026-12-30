"""Version alignment, historical control, item-level differences and unique costs. Offline only."""

import json, re, sys, sqlite3, ast
from pathlib import Path
from r9_summary import load, read, write, compare


def main(root, out):
    out.mkdir()
    raw = {}
    links = []
    versions = []
    sel = read(root / "selection.json")
    trial = {}
    pair = []
    dups = []
    ac = []
    changes = []
    for ver, source in [("r11", "previous"), ("r12", "unified")]:
        rows = load(root / source / "trials.csv")
        gates = load(root / source / "delivery.csv")
        assert len(rows) == 300
        trial[ver] = {r["trial_id"]: r for r in rows}
        for a in ["full", "pure", "feedback", "reuse", "equal_call"]:
            s = [x for x in rows if x["arm"] == a]
            g = [x for x in gates if x["arm"] == a]
            assert len(s) == 60
            e = sum(int(x["effective"]) for x in s)
            c = sum(float(x["cny"]) for x in s)
            versions.append(
                dict(
                    version=ver,
                    arm=a,
                    n=len(s),
                    first=sum(int(x["first"]) for x in s),
                    effective=e,
                    filtered=sum(int(x["filtered"]) for x in s),
                    total=round(c, 8),
                    per_success=round(c / e, 8),
                    **{
                        k: sum(int(x[k]) for x in g) if g else ""
                        for k in ["complete_pass", "core", "strict", "all_strict"]
                    },
                )
            )
        for c in load(root / source / "calls.csv"):
            tid = c["trial_id"]
            loc = Path("baseline") / c["path"] if ver == "r11" and tid in sel else Path(c["path"])
            folder = root / loc
            req = read(folder / "request.json")
            resp = read(folder / "response.json")
            rid = resp["id"]
            assert rid == c["response_id"]
            record = (rid, json.dumps(req, ensure_ascii=False), json.dumps(resp, ensure_ascii=False))
            assert raw.setdefault(rid, record) == record
            new = ver == "r12" and c["source"] != "historic"
            links.append(
                dict(
                    version=ver,
                    trial_id=tid,
                    slot=folder.name,
                    response_id=rid,
                    path=str(loc),
                    original=c["original"],
                    estimated_cny=float(c["estimated_cny"]),
                    incremental=int(new),
                )
            )
            if ver == "r12" and c["arm"] in ("reuse", "feedback") and c["stage"] == "generation":
                texts = "\n".join(m["content"] for m in req["messages"] if m["role"] == "user")
                assert not any(
                    x in texts
                    for x in [
                        "Repair diagnostics for the last failed circuit:",
                        "Local CE calculation",
                        "linked local sizing proposal",
                        "Planner elaboration:",
                    ]
                )
                ac.append(
                    dict(
                        trial_id=tid,
                        turn=c["ordinal"],
                        response_id=rid,
                        feedback=req["messages"][-1]["content"] if int(c["ordinal"]) > 1 else "",
                    )
                )
    paid = [r for r in links if r["incremental"]]
    assert len(paid) == len({x["response_id"] for x in paid}) and not {x["response_id"] for x in paid} & {
        x["response_id"] for x in links if x["version"] == "r11"
    }
    assert len(raw) == len(paid) + len(load(root / "previous/calls.csv")) + len(
        load(root / "previous/quantity.csv")
    )
    assert [
        (r["trial_id"], r["turn"], r["feedback"])
        for r in sorted(ac, key=lambda v: (v["trial_id"], v["turn"]))
    ] == [
        (r["trial_id"], r["turn"], r["feedback"])
        for r in sorted(load(root / "ac_messages.csv"), key=lambda v: (v["trial_id"], v["turn"]))
    ]
    for tid, r in sorted(trial["r12"].items()):
        if r["arm"] != "full":
            continue
        pref = tid.rsplit("/", 1)[0]
        v = dict(trial_id=tid, k=r["repeat"], t=r["task"])
        for ver in trial:
            for a in ["full", "pure", "feedback", "reuse", "equal_call"]:
                row = trial[ver][pref + "/" + a]
                v[ver + "_" + a] = int(row["effective"])
        pair.append(v)
    tasks = []
    for t in sorted({x["t"] for x in pair}):
        pp = [x for x in pair if x["t"] == t]
        assert len(pp) == 3
        tasks.append(dict(task=t, **{k: sum(x[k] for x in pp) for k in pair[0] if k.startswith("r1")}))
    for ver, a in [
        ("r11", "full"),
        ("r11", "feedback"),
        ("r11", "reuse"),
        ("r12", "feedback"),
        ("r12", "reuse"),
        ("r12", "pure"),
        ("r12", "equal_call"),
    ]:
        grid = [
            dict(k=v["k"], t=v["t"], arm=b, effective=str(v[key]))
            for v in pair
            for b, key in [("full", "r12_full"), ("other", ver + "_" + a)]
        ]
        changes.append(dict(against=ver + "_" + a, **compare(grid, "effective", "other")))
    for x in load(root / "unified/attempts.csv"):
        refs = re.findall(r"(?im)^\s*(\S+_DUP\d+)\s", x["netlist"] or "")
        if refs:
            dups.append(
                dict(trial_id=x["trial_id"], attempt=x["attempt"], passed=x["passed"], refs=" ".join(refs))
            )
    rank = []
    lookup = load(root / "lookup.csv")
    for x in load(root / "ranking.csv"):
        tid = x["trial_id"]
        same = [v for v in lookup if v["trial_id"] == tid]
        assert len(same) == 2

        def gaps(idx):
            return json.loads(next(v["miss"] for v in same if v["index"] == idx))

        new = gaps(x["new"])
        old = gaps(x["old"])
        d = root / tid
        assert len(new) == sum(not y for y in read(d / "retrieved.json").values())
        assert read(d / "candidates.json")["selected"] == int(x["new"])
        a, b = ast.literal_eval(x["reports"])
        rank.append(
            dict(
                trial_id=tid,
                switched=int(x["old"] != x["new"]),
                zero=int(x["zero"]),
                previous_gaps=old,
                gaps=new,
                rule_gap=a["gaps"],
                second_gap=b["gaps"],
                effective=trial["r12"][tid]["effective"],
            )
        )
    db = sqlite3.connect(out / "index.sqlite")
    db.execute("CREATE TABLE raw(response_id TEXT PRIMARY KEY, request TEXT, response TEXT)")
    db.executemany("INSERT INTO raw VALUES(?,?,?)", raw.values())
    for name, data in [
        ("versions", versions),
        ("calls", links),
        ("paid", paid),
        ("pairs", pair),
        ("by_task", tasks),
        ("contrasts", changes),
        ("duplicates", dups),
        ("ranking", rank),
        ("ac", ac),
    ]:
        write(out / (name + ".csv"), data)
        cols = list(data[0])
        db.execute("CREATE TABLE " + name + " (" + ",".join('"' + k + '"' for k in cols) + ")")
        db.executemany(
            "INSERT INTO " + name + " VALUES (" + ",".join("?" for _ in cols) + ")",
            [[str(r[k]) if isinstance(r[k], list) else r[k] for k in cols] for r in data],
        )
    db.execute("create unique index slot on calls(version,trial_id,slot)")
    db.execute("create unique index paid_id on paid(response_id)")
    db.commit()
    db.close()
    print(
        "distinct", len(raw), "new", len(paid), "ac", len(ac), "rank", len(rank), "duplicate decks", len(dups)
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
