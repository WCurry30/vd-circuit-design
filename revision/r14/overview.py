"""Reconcile three distinct populations, historical slots and independent XML evidence."""

from summary14 import read, write, load
from diagnose11 import check_xml
from pathlib import Path
from collections import Counter
import json, sys, sqlite3


def summarize(root, dest):
    dest.mkdir()
    trials = []
    bill = []
    gates = []
    counts = []
    links = []
    ids = set()
    details = []
    xml = []
    plans = []
    mismatch = []
    for pop, base in [
        ("dev_patch", root / "patch12"),
        ("same_posthoc", root / "patch13"),
        ("transfer_first", root),
    ]:
        u = base / "unified"
        orig = load(base / "delta.csv") if pop != "transfer_first" else []
        calls = load(u / "calls.csv")
        ts = load(u / "trials.csv")
        maps = load(u / "delivery.csv")
        ds = {r["trial_id"]: r for r in maps}
        net = 0
        for c in calls:
            rid = c["response_id"]
            assert rid not in ids
            ids.add(rid)
            folder = base / c["path"]
            o = read(folder / "origin.json")
            assert (c["source"] == "historic") == o["reused"]
            if not o["reused"]:
                net += float(c["new_cny"])
                if orig:
                    assert (
                        c["arm"] in ["full", "pure"]
                        and c["stage"] == "generation"
                        and int(c["ordinal"]) >= read(base / "allowed.json")["first_possible"][c["trial_id"]]
                    )
            links.append(dict(population=pop, **c))
        new = [c for c in calls if c["source"] != "historic"]
        prior = len(calls) - len(new)
        if orig:
            assert sum(int(r["new_calls"]) for r in orig) == len(new)
            job = "main" if pop == "dev_patch" else "held"
            assert len(read(base / job / "done.json")["new"]) == len(new)
        bill.append(
            dict(
                population=pop,
                trial_count=len(ts),
                responses=len(calls),
                reuse=prior,
                new=len(new),
                tokens=sum(int(r["tokens"]) for r in new),
                new_cny=round(net, 8),
            )
        )
        for row in load(base / "results/summary.csv"):
            if row["sample"] == "all":
                counts.append(dict(population=pop, **row))
        for r in ts:
            tid = r["trial_id"]
            trials.append(dict(population=pop, **r))
            d = base / tid
            n = int(r["generations"])
            a = r["arm"]
            h = read(d / "history.json")
            assert len(h) == n
            if a == "full":
                plan = read(d / "candidates.json")
                dec = read(d / "decision.json")
                v = [x for x in plan["candidates"] if "plan" in x]
                assert (
                    dec["new"] == plan["selected"] and dec["old"] == max(v, key=lambda x: x["score"])["index"]
                )
                plans.append(
                    dict(
                        population=pop,
                        trial_id=tid,
                        chosen=dec["new"],
                        similarity=dec["old"],
                        switch=int(dec["new"] != dec["old"]),
                        first_diff=int(dec["new"] != 0),
                        valid=len(v),
                        reason=dec["reason"],
                        effective=r["effective"],
                    )
                )
            if tid in ds:
                g = ds[tid]
                gates.append(dict(population=pop, **g))
                if int(g["core"]):
                    loc = d / f"attempt_{n}/core"
                    pins, parts, rails = check_xml(loc)
                    b = json.loads(g["before"])
                    z = json.loads(g["after"])
                    assert len(b) == len(z) > 0
                    delta = max(abs(x - y) for x, y in zip(b, z))
                    assert delta < 1e-6
                    xml.append(
                        dict(
                            population=pop,
                            trial_id=tid,
                            pins=pins,
                            parts=parts,
                            fixture_rails=rails,
                            max_delta=delta,
                        )
                    )
            if pop == "transfer_first" and a == "pure" and not n:
                for j in range(1, int(r["prep"]) + 1):
                    folder = d / f"planning_{j}"
                    req = read(folder / "request.json")
                    ans = json.loads(read(folder / "response.json")["choices"][0]["message"]["content"])
                    options = {}
                    for msg in req["messages"]:
                        if msg["role"] == "user" and msg["content"].startswith("["):
                            for entry in json.loads(msg["content"]):
                                options[entry["option"]] = entry
                    for entry in ans.get("components", []):
                        name = entry.get("option")
                        item = options.get(name, {})
                        expected = (item.get("component") or {}).get("lib_id")
                        if not expected or expected != entry.get("lib_id"):
                            mismatch.append(
                                dict(
                                    trial_id=tid,
                                    attempt=j,
                                    option=name,
                                    query=item.get("query"),
                                    returned=expected,
                                    selected=entry.get("lib_id"),
                                )
                            )
        for a in ["full", "pure"]:
            subset = [g for g in maps if g["arm"] == a]
            details.append(
                dict(
                    population=pop,
                    arm=a,
                    **{
                        k: sum(int(r[k]) for r in subset)
                        for k in ["effective", "complete_pass", "core", "strict", "all_strict"]
                    },
                )
            )
    assert (
        len(trials) == 400
        and len(gates) == 160
        and len(set((r["population"], r["trial_id"]) for r in trials)) == 400
    )
    for name, rows in [
        ("trials", trials),
        ("billing", bill),
        ("calls", links),
        ("delivery", gates),
        ("summary", counts),
        ("delivered", details),
        ("xml", xml),
        ("pure_errors", mismatch),
        ("selection", plans),
    ]:
        write(dest / (name + ".csv"), rows)
    conn = sqlite3.connect(dest / "index.sqlite")
    for key in ["trials", "calls", "delivery", "selection", "xml", "billing", "pure_errors"]:
        rows = load(dest / (key + ".csv"))
        cols = list(rows[0])
        assert all(list(r) == cols for r in rows)
        conn.execute("create table " + key + " (" + ",".join('"' + x + '" TEXT' for x in cols) + ")")
        conn.executemany(
            "insert into " + key + " values (" + ",".join(["?"] * len(cols)) + ")",
            [list(r.values()) for r in rows],
        )
    conn.execute("create unique index ix on trials(population,trial_id)")
    conn.execute("create unique index rx on calls(response_id)")
    conn.commit()
    assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
    conn.close()
    print(bill, len(xml), len(mismatch), Counter(x["population"] for x in plans if x["switch"]))


if __name__ == "__main__":
    summarize(Path(sys.argv[1]), Path(sys.argv[2]))
