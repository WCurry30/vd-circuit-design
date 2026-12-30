"""Independent archive checks. Python standard library only, without network access or inference."""

import csv, sqlite3, tarfile, sys, json, re, tempfile
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone, timedelta


def rows(file):
    with file.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def obj(file):
    return json.loads(file.read_text())


def verify(root):
    folder = root / "combined"
    info = obj(folder / "audit.json")
    protocol = obj(root / "slice_protocol.json")
    assert (
        protocol["tasks"] == sorted(obj(root / "protocol.json")["development"]["blocks"]["2"]["tasks"])[::2]
    )
    con = sqlite3.connect((folder / "replay.sqlite").as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    assert con.execute("pragma integrity_check").fetchone()[0] == "ok"
    assert con.execute("select count(*) from raw").fetchone()[0] == info["unique"]
    trials = {r["trial_id"]: r for r in con.execute("select * from trials")}
    assert len(trials) == 900 == info["trials"] and info["replayed"] == 301 - info["incomplete"]
    money = 0
    new = set()
    trace = defaultdict(list)
    refs = set()
    for r in con.execute("select * from trace"):
        tid = r["trial_id"]
        trace[tid].append(r)
        refs.add(r["response_id"])
        q, y, m = [json.loads(r[k]) for k in ("request", "response", "meter")]
        tag = trials[tid]["model"]
        assert y["id"] == r["response_id"] and q["model"] == y["model"] == m["model"] == protocol[
            "models"
        ].get(tag, protocol["reference"])
        assert (
            q["seed"] == m["seed"]
            and m["tokens"] == y["usage"]["total_tokens"] == r["input"] + r["output"] == r["tokens"]
        )
        assert m["finish"] == y["choices"][0]["finish_reason"] in ("stop", "length")
        off = 2 <= datetime.fromtimestamp(y["created"], tz=timezone(timedelta(hours=8))).hour < 8
        rates = {
            z["componentCode"]: float(z["realTimePriceCnyUnit"]) / 1000
            for z in protocol["prices"]
            if z["playgroundName"] == q["model"]
            and (not z["coordinateDesc"] or off == z["coordinateDesc"].endswith("时段: 2点～8点"))
        }
        i = rates["input-tokens"]
        bill = (
            i * (r["input"] - r["cached"])
            + rates.get("cached-input-tokens", i) * r["cached"]
            + rates["output-tokens"] * r["output"]
        )
        assert abs(bill - r["cny"]) < 1e-8
        if r["fresh"] and not r["shared"]:
            assert r["response_id"] not in new
            new.add(r["response_id"])
            money += bill
        path = Path(r["path"])
        assert path.parts[0] in ["revised14", "revised15", "revised16"]
        here = root / path
        assert (
            obj(here / "request.json") == q
            and obj(here / "response.json") == y
            and obj(here / "meter.json") == m
        )
    assert len(refs) == info["unique"] and len(new) == info["new"] and abs(money - info["new_cny"]) < 1e-7
    assert sum(map(len, trace.values())) == info["links"]
    for tid, t in trials.items():
        p = Path(t["evidence"])
        d = root / p
        h = obj(d / "history.json")
        rec = obj(d / "result.json")
        n = len(h)
        calls = trace[tid]
        assert n == t["generation"] <= 3 and not any(x["passed"] for x in h[:-1])
        assert bool(h and h[-1]["passed"]) == bool(t["raw"]) == rec["passed"] and t["effective"] == int(
            rec["effective"]
        )
        assert len(calls) == n + t["planning"] and len({c["response_id"] for c in calls}) == len(calls)
        assert (
            sum(c["tokens"] for c in calls) == t["tokens"]
            and abs(sum(c["cny"] for c in calls) - t["cny"]) < 1e-7
        )
        if t["pop"] == "slice":
            assert t["t"] in protocol["tasks"] and t["k"] == "2"
        if t["arm"] == "equal_call" and n:
            first = next(c for c in trace[tid.replace("/equal_call", "/full")] if c["slot"] == "generation_1")
            for c in calls:
                if c["stage"] == "generation":
                    assert (
                        json.loads(c["request"])["messages"] == json.loads(first["request"])["messages"]
                        and c["response_id"] != first["response_id"]
                    )
        if t["arm"] == "unbound":
            assert not obj(d / "retrieved.json")
        if t["arm"] == "first":
            assert obj(d / "candidates.json")["selected"] == 0
        assert len(list(d.glob("*/transport.json"))) == 0
    for s in rows(folder / "summary.csv"):
        g = [r for r in trials.values() if all(r[k] == s[k] for k in ["pop", "model", "arm"])]
        assert len(g) == int(s["n"])
        for field in "first raw effective filtered planning generation tokens cny nocache".split():
            assert abs(sum(r[field] for r in g) - float(s[field])) < 1e-7
    for s in rows(folder / "paired.csv"):
        g = {
            (r["k"], r["t"], r["arm"]): r[s["metric"]]
            for r in trials.values()
            if r["pop"] == s["pop"] and r["model"] == s["model"]
        }
        diff = defaultdict(int)
        pairs = []
        for (k, t, a), v in g.items():
            if a == "full" and not any(
                r["pop"] == s["pop"]
                and r["model"] == s["model"]
                and r["k"] == k
                and r["t"] == t
                and r["arm"] in ("full", s["other"])
                and r["incomplete"]
                for r in trials.values()
            ):
                delta = v - g[k, t, s["other"]]
                diff[t] += delta
                pairs.append(delta)
        assert (
            len(pairs) == int(s["pairs"])
            and pairs.count(1) == int(s["wins"])
            and pairs.count(-1) == int(s["losses"])
        )
        null = [0]
        for x in diff.values():
            if x:
                null = [j + v for j in null for v in (x, -x)]
        assert sum(abs(z) >= abs(sum(pairs)) for z in null) / len(null) == float(s["task_swap_p"])
    assert obj(root / "protocol.json")["r14_files"] == info["frozen"] == 229
    assert len({r["evidence"] for r in trials.values()}) == 860
    assert sum(r["incomplete"] for r in trials.values()) == info["incomplete"]
    assert len(rows(folder / "transport.csv")) == info["unmetered"]
    grid = obj(root / "protocol.json")["development"]["blocks"]
    bench = obj(root / "requirements.json")
    baseline = {
        (r["k"], r["t"], r["a"]): r["messages"] for r in obj(root / "baseline_protocol.json")["slots"]
    }
    assert len(baseline) == 120
    for tid, r in trials.items():
        k, t, a = r["k"], r["t"], r["arm"]
        p = grid[k]
        last = r["generation"]
        d = root / r["evidence"]
        steps = list(con.execute("select * from attempts where trial_id=? order by n", (tid,)))
        assert len(steps) == last and (last == 3 or r["raw"] or r["no_generation"] or r["incomplete"])
        for z in steps:
            file = d / f"attempt_{z['n']}/score.json"
            ev = obj(file) if file.exists() else {}
            assert z["passed"] == bool(ev.get("passed")) and z["measured"] == ev.get("measured")
        y = bench[t]["checks"][0]["target"]["value"]
        m = steps[-1]["measured"] if steps else None
        assert (
            y == r["target"]
            and r["measured"] == m
            and r["loss"] == (min(1, abs(m - y) / abs(y)) if m is not None else 1)
        )
        for c in trace[tid]:
            q = json.loads(c["request"])
            j = int(c["slot"].split("_")[-1])
            g = c["stage"] == "generation"
            assert q["seed"] == p["seeds"][t] + j - 1 + (
                p["control_offset"][t] if g and a == "equal_call" else 0
            )
            if a in ("direct", "spicepilot"):
                assert q["messages"] == baseline[k, t, a] and g
            if c["fresh"]:
                assert g and c["path"].startswith("revised16/")
            if a == "no_preparation":
                assert g and not obj(d / "bindings.json") and not obj(d / "rail_policy.json")["planned"]
            if a == "no_family_prompts" and g:
                assert "Generate one complete Ngspice circuit." in q["messages"][0]["content"]
            if a == "no_cleanup" and g and j == 1:
                assert c["response_id"] == next(
                    x["response_id"]
                    for x in trace[tid.replace("/no_cleanup", "/full")]
                    if x["slot"] == "generation_1"
                )
    for r in rows(folder / "loss.csv"):
        g = [x for x in trials.values() if x["pop"] == "dev" and r["arm"] == x["arm"]]
        assert len(g) == 60 and abs(sum(x["loss"] for x in g) / 60 - float(r["mean_loss"])) < 1e-8
    for r in rows(folder / "delivery.csv"):
        if int(r["core"]):
            x = trials[r["trial_id"]]
            d = root / x["evidence"] / f"attempt_{x['generation']}/core"
            assert (
                obj(d / "remapped/joint_evaluation.json")["passed"]
                and (d / "design.xml").stat().st_size
                and (d / "design.kicad_sch").stat().st_size
            )
    for r in rows(folder / "transport.csv"):
        path = root / r["event"]
        assert obj(path)["error"] == r["error"]
        if r["restored"] == "1" and r["event"].startswith("revised15/"):
            target = (
                root / "revised16" / "qwen38/2/eda_027/feedback/generation_3"
                if "eda_027" in r["event"]
                else root / "revised15" / Path(*Path(r["event"]).parts[2:-1])
            )
            assert (
                obj(path.parent / "request.json") == obj(target / "request.json")
                and (target / "response.json").exists()
            )
    look = rows(folder / "lookup_trials.csv")
    parts = rows(folder / "lookup_parts.csv")
    assert len(look) == 110
    for z in rows(folder / "lookup.csv"):
        group = [u for u in look if u["pop"] == z["pop"]]
        sub = [u for u in parts if u["pop"] == z["pop"]]
        assert (
            len(group) == int(z["n"])
            and len(sub) == int(z["queries"])
            and sum(u["on"] != u["off"] for u in sub) == int(z["changed"])
        )
        for key in ("on", "off"):
            assert abs(sum(float(u[key]) for u in group) / len(group) - float(z[key])) < 1e-8
    for item in obj(root / "revised15/contrast/archive_sources.json"):
        if item["task"] in bench:
            assert item["requirement"] == bench[item["task"]]["user_requirement"]
    flags = rows(folder / "terminal_audit.csv")
    assert {r["trial_id"] for r in flags} == {k for k, t in trials.items() if not t["raw"]}
    for agg in rows(folder / "terminal_summary.csv"):
        group = [r for r in flags if all(r[k] == agg[k] for k in ("pop", "model", "arm"))]
        assert len(group) == int(agg["failed"])
        for key in list(agg)[4:]:
            assert int(agg[key]) == sum(int(x[key]) for x in group)
    old = root / "revised15/qwen38/2/eda_027/feedback"
    fixed = root / "revised16/qwen38/2/eda_027/feedback"
    assert obj(old / "result.json")["error"] == "timeout_no_response"
    assert (
        obj(old / "history.json") == obj(fixed / "history.json")[:2] and len(obj(fixed / "history.json")) == 3
    )
    assert len(rows(folder / "case_steps.csv")) == sum(
        r["generation"] for r in trials.values() if r["arm"] == "full" and r["pop"] == "dev"
    )
    con.close()
    print(info, "offline verification OK")


if __name__ == "__main__":
    base = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        seen = set()
        stage = []
        with tarfile.open(base / "r16_archive.tar.gz") as arc:
            for member in arc:
                p = Path(member.name)
                assert not p.is_absolute() and ".." not in p.parts and p not in seen and member.isfile()
                seen.add(p)
                b = arc.extractfile(member).read()
                assert not re.search(rb"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", b), p
                f = root / p
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b)
                if len(p.parts) == 1 or (
                    len(p.parts) == 2 and p.parts[0] in ("combined", "contrast", "legacy", "late", "scripts")
                ):
                    stage.append(p)
        verify(root)
        if "--stage" in sys.argv:
            for p in stage:
                f = base / p
                f.parent.mkdir(exist_ok=True)
                src = (root / p).read_bytes()
                if not f.exists():
                    with f.open("xb") as fh:
                        fh.write(src)
                assert f.read_bytes() == src
