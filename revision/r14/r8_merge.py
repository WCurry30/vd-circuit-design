"""Build portable, offline relational data from the evidence tree. Requires only Python 3.9+ stdlib."""

import ast, json, sqlite3, sys, tempfile
from statistics import mean
from datetime import datetime, timezone, timedelta
from pathlib import Path
from r8_summary import load, write, read, aggregate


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

    for scope, src in [("main", "results/calls.csv"), ("choice", "choice/calls.csv")]:
        for x in load(base / src):
            k = int(x.get("k", 1))
            t = x["task"]
            a = x["arm"] if scope == "main" else "llm_choice"
            trial = f"{scope}/{k}/{t}/{a}"
            path = (Path("main") / str(k) if scope == "main" else Path("choice/samples")) / x["path"]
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
            stage = x["stage"] if scope == "main" else "choice"
            source = x.get("source", "choice")
            old = source == "historic"
            cost = price(m)
            assert not old or origin["reused"]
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
                    original=x.get("original", str(Path("revised8") / path)),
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
                links.append(dict(trial_id=f"main/{k}/{t}/equal_call", response_id=rid, shared=1))
    byid = {r["response_id"]: r for r in calls}
    bytrial = {}
    for x in links:
        bytrial.setdefault(x["trial_id"], []).append(byid[x["response_id"]])

    def norm(row):
        r = canonical(row)
        tid = f"main/{r['repeat']}/{r['task']}/{r['arm']}"
        return dict(trial_id=tid, **r)

    for row in load(base / "results/trials.csv"):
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
    for row in load(base / "results/attempts.csv"):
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
    delivery = [norm(r) for r in load(base / "results/delivery.csv")]
    for r in delivery:
        for key in ("missing", "issues", "planned", "actual", "supplied", "conditions"):
            r[key] = json.dumps(ast.literal_eval(r[key]), ensure_ascii=False)
    choices = []
    lookup = read(base / "inputs/lookup.json")
    design = {x["t"]: x for x in read(base / "choice/protocol.json")["tasks"]}
    choice_inputs = []
    for row in load(base / "choice/cases.csv"):
        t = row.pop("t")
        tid = f"choice/1/{t}/llm_choice"
        [c] = bytrial[tid]
        assert c["estimated_cny"] == float(row["fee"])
        payload = read(base / "inputs" / (t + ".json"))
        cand = payload["pool"]["candidates"][:2]
        data = design[t]
        req = read(base / c["path"] / "request.json")
        options = json.loads(req["messages"][1]["content"])["options"]
        assert all(options[l] == cand[data[l]]["data"] for l in ("A", "B"))
        reply = (
            read(base / c["path"] / "response.json")["choices"][0]["message"]["content"].strip().upper()
        )
        assert (
            reply == row["reply"] and data[reply] == int(row["selected"]) and int(row["a"]) == data["A"]
        )
        assert int(row["ranked"]) == max(cand, key=lambda v: v["score"])["index"]
        for key in ("a", "selected", "ranked"):
            row[key] = int(row[key])
        for key in ("first", "second", "similarity", "llm", "fee"):
            row[key] = float(row[key])
        sc = [mean(x["hits"]) for x in lookup[t]]
        assert (
            sc == [row["first"], row["second"]]
            and sc[row["ranked"]] == row["similarity"]
            and sc[row["selected"]] == row["llm"]
        )
        choices.append(
            dict(trial_id=tid, task=t, repeat=1, arm="llm_choice", response_id=c["response_id"], **row)
        )
        choice_inputs.append(
            dict(
                task=t,
                pool_json=json.dumps(payload, ensure_ascii=False),
                lookup_json=json.dumps(lookup[t], ensure_ascii=False),
            )
        )
    for r in load(base / "choice/summary.csv"):
        group = [c for c in choices if c["layer"] == r["layer"]]
        assert all(
            mean(c[key] for c in group) == float(r[key]) for key in ("first", "similarity", "llm")
        )
        assert abs(sum(c["fee"] for c in group) - float(r["extra_cost"])) < 1e-8
    assert (
        len(trials) == 300
        and len(choices) == 50
        and len(delivery) == 120
        and len(links) == len(calls) + 180
    )
    assert len(attempts) == sum(x["generations"] for x in trials) and {
        r["trial_id"] for r in trials + choices
    } == set(bytrial)
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "replay"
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
        ("choices", choices),
        ("raw", raw),
        ("choice_inputs", choice_inputs),
        (
            "tasks",
            [dict(task=t, case_json=json.dumps(obj, ensure_ascii=False)) for t, obj in inputs.items()],
        ),
        ("queries", [norm(r) for r in load(base / "binding_review/queries.csv")]),
        ("binding_errors", [norm(r) for r in load(base / "binding_review/failures.csv")]),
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
        ("choices", "trial_id"),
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
        schema=1,
        trials=len(trials),
        attempts=len(attempts),
        choice=len(choices),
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
