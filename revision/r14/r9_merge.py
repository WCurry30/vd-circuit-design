"""Build portable, offline relational data from the evidence tree. Requires only Python 3.9+ stdlib."""

import ast, json, sqlite3, sys, tempfile
from r9_summary import compare
from datetime import datetime, timezone, timedelta
from pathlib import Path
from r9_summary import load, write, read, aggregate


def canonical(row):
    r = row.copy()
    if "t" in r:
        assert r.get("task", r["t"]) == r["t"]
        r["task"] = r.pop("t")
    r["repeat"] = int(r.pop("k"))
    for k, v in r.items():
        if k == "turn":
            r[k] = int(v)
        if v in ("True", "False"):
            r[k] = int(v == "True")
    return r


def build(base, out):
    if not __debug__:
        raise RuntimeError("Do not use -O")
    out.mkdir()
    cfg = read(base / "protocol.json")
    calls = []
    seen = set()
    links = []
    raw = []
    trials = []
    attempts = []
    selection = []
    inputs = read(base / "inputs/cases.json")
    assert set(inputs) == set(cfg["blocks"]["1"]["tasks"])
    extra = read(base / "qualify/requirements.json")
    assert not (set(inputs) & set(extra))
    inputs.update(extra)
    oldcalls = {r["response_id"]: r for r in load(base / "previous/calls.csv")}
    fee = {
        (p["coordinateDesc"].split()[-1].startswith("2点"), p["componentCode"]): float(
            p["realTimePriceCnyUnit"]
        )
        / 1000
        for p in read(base / "pricing.json")["model_prices"]
    }

    def price(m):
        off = 2 <= datetime.fromtimestamp(m["created"], tz=timezone(timedelta(hours=8))).hour < 8
        a, b, c = [fee[off, k] for k in ["input-tokens", "output-tokens", "cached-input-tokens"]]
        return round((m["input"] - m["cached"]) * a + m["output"] * b + m["cached"] * c, 8)

    for scope, src in [("main", "results/calls.csv"), ("held", "held_results/calls.csv")]:
        for x in load(base / src):
            k = int(x.get("k", 1))
            t = x["task"]
            a = x["arm"]
            trial = f"{scope}/{k}/{t}/{a}"
            path = (Path(scope) / str(k)) / x["path"]
            d = base / path
            req, resp, m, origin = [
                read(d / (s + ".json")) for s in ("request", "response", "meter", "origin")
            ]
            rid = resp["id"]
            assert rid not in seen
            seen.add(rid)
            assert (
                m["task"] == t
                and m["arm"] == x["arm"]
                and m["seed"] == req["seed"] == int(x["seed"])
                and m["model"] == resp["model"] == req["model"] == cfg["model"]
            )
            u = resp["usage"]
            assert [m[j] for j in ("input", "output", "cached", "tokens")] == [
                u[j]
                for j in (
                    "prompt_tokens",
                    "completion_tokens",
                    "prompt_cache_hit_tokens",
                    "total_tokens",
                )
            ]
            assert all(str(val) == x[key] for key, val in m.items()) and price(m) == float(x["cny"])
            stage = x["stage"]
            source = x["source"]
            old = source == "historic"
            cost = price(m)
            assert old == origin["reused"] == (rid in oldcalls)
            if old:
                assert (
                    scope == "main"
                    and oldcalls[rid]["path"] == str(path)
                    and float(oldcalls[rid]["estimated_cny"]) == cost
                )
            if scope == "held":
                assert not old and t in extra
            calls.append(
                dict(
                    response_id=rid,
                    trial_id=trial,
                    scope=scope,
                    repeat=k,
                    task=t,
                    arm=a,
                    stage=stage,
                    ordinal=m["ordinal"],
                    source=source,
                    original=x["original"],
                    path=str(path),
                    reason=origin["why"],
                    model=m["model"],
                    seed=m["seed"],
                    created=m["created"],
                    finish=m["finish"],
                    input_tokens=m["input"],
                    output_tokens=m["output"],
                    cached_tokens=m["cached"],
                    tokens=m["tokens"],
                    seconds=float(x["seconds"]),
                    estimated_cny=cost,
                    new_cny=0.0 if old else cost,
                    uncached_cny=float(x["nocache"]),
                )
            )
            raw.append(
                dict(
                    response_id=rid,
                    request=json.dumps(req, ensure_ascii=False),
                    response=json.dumps(resp, ensure_ascii=False),
                    origin=json.dumps(origin, ensure_ascii=False),
                )
            )
            links.append(dict(trial_id=trial, response_id=rid, shared=0))
            if a == "full" and stage == "planning":
                links.append(dict(trial_id=f"{scope}/{k}/{t}/equal_call", response_id=rid, shared=1))
    byid = {r["response_id"]: r for r in calls}
    bytrial = {}
    for x in links:
        bytrial.setdefault(x["trial_id"], []).append(byid[x["response_id"]])

    def norm(row):
        r = canonical(row)
        scope = "held" if r["task"] in extra else "main"
        tid = f"{scope}/{r['repeat']}/{r['task']}/{r['arm']}"
        return dict(trial_id=tid, scope=scope, **r)

    for row in load(base / "results/trials.csv") + load(base / "held_results/trials.csv"):
        r = norm(row)
        tid = r["trial_id"]
        members = bytrial[tid]
        d = base / tid
        rec = read(d / "result.json")
        history = read(d / "history.json")
        for j in ("calls", "prep", "generations", "tokens", "gen_tokens", "historic", "events"):
            r[j] = int(r[j])
        for j in ("seconds", "cny", "nocache", "prep_cny", "gen_cny"):
            r[j] = float(r[j])
        assert all(r[key] == v for key, v in rec.items()) and len(members) == r["calls"]
        assert (
            sum(y["tokens"] for y in members) == r["tokens"]
            and round(sum(y["estimated_cny"] for y in members), 8) == r["cny"]
        )
        assert len(history) == r["generations"] <= 3 and not any(y["passed"] for y in history[:-1])
        assert r["passed"] == bool(history and history[-1]["passed"]) and r["first"] == bool(
            history and history[0]["passed"]
        )
        assert r["filtered"] <= r["effective"] <= r["passed"]
        trials.append(r)
    for row in load(base / "results/attempts.csv") + load(base / "held_results/attempts.csv"):
        r = norm(row)
        tid = r["trial_id"]
        n = int(r.pop("n"))
        d = base / tid
        h = read(d / "history.json")[n - 1]
        [call] = [v for v in bytrial[tid] if v["stage"] == "generation" and v["ordinal"] == n]
        assert r["passed"] == h["passed"] and r["deck"] == bool(h["deck"])
        if h["deck"]:
            assert read(d / f"attempt_{n}/score.json")["passed"] == h["passed"]
        r["events"] = int(r["events"])
        for key in ("aliases", "refs"):
            r[key] = json.dumps(ast.literal_eval(r[key]), ensure_ascii=False)
        attempts.append(
            dict(
                **r,
                attempt=n,
                response_id=call["response_id"],
                netlist=h["deck"],
                normalized=read(d / f"attempt_{n}/normalization.json")["normalized"]
                if h["deck"]
                else None,
                feedback=h.get("feedback"),
            )
        )
    for k in ("1", "2", "3"):
        selection.extend(norm(r) for r in load(base / "audit_ok" / k / "selections.csv"))
    selection.extend(norm(r) for r in load(base / "held_audit/1/selections.csv"))
    delivery = [
        norm(r) for r in load(base / "results/delivery.csv") + load(base / "held_results/delivery.csv")
    ]
    for r in delivery:
        for key in ("missing", "issues", "planned", "actual", "supplied", "conditions"):
            r[key] = json.dumps(ast.literal_eval(r[key]), ensure_ascii=False)
    assert len(trials) == 340 and len(delivery) == 136 and len(links) == len(calls) + 204
    assert len(attempts) == sum(x["generations"] for x in trials) and {
        r["trial_id"] for r in trials
    } == set(bytrial)
    assert (
        len([r for r in calls if r["scope"] == "main" and r["source"] != "historic"])
        <= read(base / "scope.json")["max_new"]
    )
    assert sum(r["scope"] == "held" for r in calls) <= read(base / "held_protocol.json")["cap"]
    for r in selection:
        q = r["q"].strip().lower().replace("_", " ")
        r["kind"] = (
            "net_label"
            if q in ("net label", "netlabel")
            else "external_source"
            if q in ("ac voltage source", "dc voltage source", "dc power source", "dc power supply")
            else "library"
        )
    for r in delivery:
        parts = [p for p in selection if p["trial_id"] == r["trial_id"]]
        assert r["complete"] == bool(parts and all(p["lib"] for p in parts))
        r["all_core"] = r["complete"] * r["core"]
        r["all_strict"] = r["complete"] * r["strict"]
        r["no_generic"] = int(
            bool(
                r["all_strict"]
                and all(not p["role_only"] and "bnc" not in p["q"].lower() for p in parts)
            )
        )
        r["library_only"] = int(
            bool(r["effective"] and parts and all(p["lib"] for p in parts if p["kind"] == "library"))
        )
    previous = {r["trial_id"]: r for r in load(base / "previous/trials.csv")}
    oldgate = {r["trial_id"]: r for r in load(base / "previous/delivery.csv")}
    gates = {r["trial_id"]: r for r in delivery}
    slots = read(base / "scope.json")["slots"]
    changed = {f"main/{x['k']}/{x['t']}/{a}" for x in slots for a in x["arms"]}
    delta = []
    for r in trials:
        if r["scope"] == "held":
            continue
        tid = r["trial_id"]
        old = previous[tid]
        group = bytrial[tid]
        cur = gates.get(tid, {})
        prev = oldgate.get(tid, {})
        if tid not in changed:
            assert all(
                str(r[j]) == old[j]
                for j in ["passed", "first", "effective", "filtered", "tokens", "generations"]
            ) and all(c["source"] == "historic" for c in group)
            for key in ["complete", "core", "strict"]:
                assert str(cur.get(key, "")) == prev.get(key, "")
        else:
            delta.append(
                dict(
                    trial_id=tid,
                    before=old["effective"],
                    after=r["effective"],
                    old_first=old["first"],
                    first=r["first"],
                    new_calls=sum(c["source"] != "historic" for c in group),
                    shared_prep=r["arm"] == "equal_call",
                    cost_before=old["cny"],
                    cost_after=r["cny"],
                )
            )
    assert len(changed) == len(delta) == 8
    checks = []
    for scope in ["main", "held"]:
        subset = [dict(k=r["repeat"], t=r["task"], **r) for r in delivery if r["scope"] == scope]
        for key in [
            "effective",
            "complete_pass",
            "core",
            "strict",
            "all_core",
            "all_strict",
            "no_generic",
            "library_only",
        ]:
            counts = {a: sum(x[key] for x in subset if x["arm"] == a) for a in ["full", "pure"]}
            checks.append(dict(scope=scope, **counts, **compare(subset, key, "pure")))
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "replay"
        h = Path(tmp) / "held"
        aggregate(base, h, ["1"], True)
        for f in h.iterdir():
            assert f.read_bytes() == (base / "held_results" / f.name).read_bytes(), f
        aggregate(base, dest, ["1", "2", "3"])
        for f in dest.iterdir():
            assert f.read_bytes() == (base / "results" / f.name).read_bytes(), f
    db = sqlite3.connect(out / "replay.sqlite")
    for name, rows in [
        ("calls", calls),
        ("links", links),
        ("trials", trials),
        ("attempts", attempts),
        ("delivery", delivery),
        ("components", selection),
        ("delta", delta),
        ("sensitivity", checks),
        ("raw", raw),
        (
            "tasks",
            [dict(task=t, case_json=json.dumps(obj, ensure_ascii=False)) for t, obj in inputs.items()],
        ),
    ]:
        if name not in ["raw", "tasks", "choice_inputs"]:
            write(out / (name + ".csv"), rows)
        cols = list(rows[0])
        assert all(list(r) == cols for r in rows)
        decl = []
        for col in cols:
            tp = {type(r[col]) for r in rows if r[col] is not None}
            kind = "INTEGER" if tp == {int} else "REAL" if tp.issubset({int, float}) else "TEXT"
            decl.append(f'"{col}" {kind}')
        db.execute(f"CREATE TABLE {name} ({','.join(decl)})")
        db.executemany(
            f"INSERT INTO {name} VALUES ({','.join('?' for _ in cols)})",
            [list(r.values()) for r in rows],
        )
    for name, col in [
        ("calls", "response_id"),
        ("raw", "response_id"),
        ("trials", "trial_id"),
        ("links", "trial_id,response_id"),
        ("attempts", "trial_id,attempt"),
        ("delivery", "trial_id"),
    ]:
        db.execute(f"CREATE UNIQUE INDEX {name}_key ON {name} ({col})")
    db.execute(
        "CREATE VIEW trace AS SELECT l.trial_id,l.shared,c.response_id,c.stage,c.ordinal,c.source,c.path,c.estimated_cny,r.request,r.response FROM links l JOIN calls c USING(response_id) JOIN raw r USING(response_id)"
    )
    assert db.execute("SELECT COUNT(*) FROM trace").fetchone()[0] == len(links)
    assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    db.commit()
    db.close()
    info = dict(
        schema=2,
        trials=len(trials),
        attempts=len(attempts),
        held=40,
        main=300,
        responses=len(calls),
        shared=len(links) - len(calls),
        new=sum(r["source"] != "historic" for r in calls),
        tokens=sum(c["tokens"] for c in calls),
        new_cny=round(sum(c["new_cny"] for c in calls), 8),
        historic_cny=round(sum(c["estimated_cny"] - c["new_cny"] for c in calls), 8),
    )
    (out / "manifest.json").write_text(json.dumps(info, indent=2))
    print(info)


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
