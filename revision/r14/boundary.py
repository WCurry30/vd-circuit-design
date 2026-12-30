"""Index actual prompt additions, not just static availability. Keep optional arms separate."""

from r9_summary import load, read, write
from pathlib import Path
import sys, json, sqlite3
from diagnose11 import check_xml


def main(root, out):
    out.mkdir()
    line = read(root / "lineage.json")
    sel = read(root / "selection.json")
    flags = []
    details = []
    summary = []
    calls = []
    raw = {}
    for version, branch in [("template_only", "previous"), ("r11", "unified")]:
        trials = load(root / branch / "trials.csv")
        assert len(trials) == 300
        for trial in trials:
            a = trial["arm"]
            tid = trial["trial_id"]
            d = root / "baseline" / tid if branch == "previous" and tid in sel else root / tid
            if a in ("feedback", "reuse"):
                assert not (d / "plan.json").exists() and not (d / "bindings.json").exists()
                assert int(trial["prep"]) == (1 if a == "reuse" else 0)
            for n in range(2, int(trial["generations"]) + 1):
                g = d / f"generation_{n}"
                note = g / "diagnostics.json"
                notes = read(note) if note.exists() else {}
                msg = read(g / "request.json")["messages"][-1]["content"]
                w = d / f"attempt_{n - 1}/normalization.json"
                wire = read(w)["wiring"] if w.exists() else []
                assert all(v in msg for v in notes.values())
                ce = int("Local CE calculation" in msg or "linked local sizing proposal" in msg)
                rc = int("rc" in notes)
                new = int("design_check" in notes)
                extra = int(bool(notes or ce or any(m in msg for m in wire)))
                if a == "equal_call":
                    assert not extra
                flags.append(
                    dict(
                        version=version,
                        trial_id=tid,
                        arm=a,
                        turn=n,
                        ce=ce,
                        rc=rc,
                        new_filter=new,
                        diag=",".join(notes),
                        wiring=int(any(m in msg for m in wire)),
                        extra=extra,
                    )
                )
            rows = [x for x in flags if x["version"] == version and x["trial_id"] == tid]
            first = next((r["turn"] for r in rows if r["extra"]), None)
            details.append(
                dict(
                    version=version,
                    trial_id=tid,
                    arm=a,
                    first_added=first,
                    changed_cap=4 - first if first else 0,
                    **{
                        k: int(any(r[k] for r in rows)) for k in ("ce", "rc", "new_filter", "wiring", "extra")
                    },
                    repair=int(bool(rows)),
                    effective=int(trial["effective"]),
                    prep=int(trial["prep"]),
                )
            )
        for a in ("full", "pure", "feedback", "reuse", "equal_call"):
            group = [x for x in details if x["arm"] == a and x["version"] == version]
            assert len(group) == 60
            summary.append(
                dict(
                    version=version,
                    arm=a,
                    **{
                        k: sum(r[k] for r in group)
                        for k in (
                            "effective",
                            "repair",
                            "extra",
                            "ce",
                            "rc",
                            "new_filter",
                            "wiring",
                            "changed_cap",
                            "prep",
                        )
                    },
                )
            )
        for c in load(root / branch / "calls.csv"):
            tid = c["trial_id"]
            u = root / "baseline" / c["path"] if branch == "previous" and tid in sel else root / c["path"]
            calls.append(
                dict(
                    version=version,
                    trial_id=tid,
                    slot=u.name,
                    response_id=c["response_id"],
                    path=str(u.relative_to(root)),
                    estimated_cny=float(c["estimated_cny"]),
                    incremental=int(branch == "unified" and c["source"] != "historic"),
                    origin=line[tid] if branch == "previous" else c["original"],
                )
            )
    for r in load(root / "evidence/paths.csv"):
        if r["version"] != "bias":
            continue
        u = root / r["path"]
        fee = next(
            (
                float(c["estimated_cny"])
                for c in load(root / "evidence/paid.csv")
                if c["response_id"] == r["response_id"]
            ),
            None,
        )
        if fee is None:
            fee = next(c["estimated_cny"] for c in calls if c["response_id"] == r["response_id"])
        calls.append(
            dict(
                **r,
                estimated_cny=fee,
                incremental=int(not read(u / "origin.json")["reused"]),
                origin=read(u / "origin.json")["path"] or r["path"],
            )
        )
    qt = root / "quantity"
    base = read(qt / "policy.json")["source"]
    t = base.split("/")[2]
    for c in load(qt / "calls.csv"):
        u = qt / "trials" / c["path"]
        o = read(u / "origin.json")
        data = read(u / "response.json")
        assert o["reused"] == (c["stage"] == "planning")
        assert data["usage"]["total_tokens"] == int(c["tokens"])
        tid = base.rsplit("/", 1)[0] + "/" + c["arm"]
        calls.append(
            dict(
                version="quantity",
                trial_id=tid,
                slot=u.name,
                response_id=data["id"],
                path=str(u.relative_to(root)),
                estimated_cny=float(c["cny"]),
                incremental=int(not o["reused"]),
                origin=o["path"] or str(u.relative_to(root)),
            )
        )
    for rec in load(qt / "probe.csv"):
        arm = rec["trial_id"].split("/")[-1]
        src = qt / "trials" / t / arm
        hist = read(src / "history.json")
        assert len(hist) <= 3 and not any(x["passed"] for x in hist[:-1])
        assert int(rec["effective"]) == read(src / "result.json")["effective"]
        for i, x in enumerate(hist, 1):
            if x["deck"]:
                a = read(src / f"attempt_{i}/score.json")
                b = read(qt / "recheck" / arm / str(i) / "score.json")
                assert x["passed"] == a["passed"] == b["passed"] and a.get("measured") == b.get("measured")
        if rec["core"] == "1":
            check_xml(src / f"attempt_{len(hist)}/core")
    for c in calls:
        u = root / c["path"]
        resp = read(u / "response.json")
        req = read(u / "request.json")
        rid = resp["id"]
        assert rid == c["response_id"] and req["model"] == resp["model"]
        v = (rid, json.dumps(req, ensure_ascii=False), json.dumps(resp, ensure_ascii=False))
        assert raw.setdefault(rid, v) == v
    paid = [x for x in calls if x["incremental"]]
    assert len(paid) == len({r["response_id"] for r in paid}) and not {r["response_id"] for r in paid} & {
        r["response_id"] for r in calls if r["version"] == "template_only"
    }
    db = sqlite3.connect(out / "index.sqlite")
    db.execute("create table raw(response_id text primary key,request text,response text)")
    db.executemany("insert into raw values(?,?,?)", raw.values())
    for name, rows in [
        ("calls", calls),
        ("paid", paid),
        ("boundary", summary),
        ("exposures", details),
        ("messages", flags),
    ]:
        write(out / (name + ".csv"), rows)
        keys = list(rows[0])
        assert all(list(x) == keys for x in rows)
        cols = ",".join('"%s"' % k for k in keys)
        db.execute(f"CREATE TABLE {name} ({cols})")
        db.executemany(
            f"INSERT INTO {name} VALUES ({','.join('?' for _ in keys)})", [list(x.values()) for x in rows]
        )
    db.execute("create unique index path on calls(version,trial_id,slot)")
    db.execute("create unique index cost on paid(response_id)")
    db.commit()
    db.close()
    print("paid", len(paid), round(sum(r["estimated_cny"] for r in paid), 8), "distinct responses", len(raw))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
