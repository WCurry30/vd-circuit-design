"""Replay exact recorded requests only. Disallow new sends while exercising the frozen stack."""

from run14 import setup
from check14 import ROOT, read, save
from r8_run import run_task
from r9_summary import write
import r8_cache, r6_run

p = setup()
assert (ROOT / "held/done.json").is_file()
original = r8_cache.restored


def locked(meter, folder, row, req):
    assert meter.read_only
    meter.send = None
    r = original(meter, folder, row, req)
    assert r is not None
    return r


r8_cache.restored = locked
cat = r6_run.Catalog()
r6_run.Catalog = lambda: cat
p["read_only"] = True
dest = ROOT / "integration" / "1"
dest.mkdir(parents=True)
rows = []
for t in p["tasks"]:
    p["origins"][t] = ["revised14/held/1"]
    run_task(dest, p, t)
    for a in p["orders"][t]:
        prev = ROOT / "held/1" / t / a
        cur = dest / t / a
        for f in [
            "result.json",
            "bindings.json",
            "retrieved.json",
            "plan.json",
            "selection.json",
            "decision.json",
        ]:
            if (cur / f).exists() or (prev / f).exists():
                assert read(cur / f) == read(prev / f)
        x, y = [read(d / "history.json") for d in (cur, prev)]
        assert len(x) == len(y)
        for i, (u, v) in enumerate(zip(x, y), 1):
            assert u["deck"] == v["deck"] and u["passed"] == v["passed"]
            if u["deck"]:
                f = f"attempt_{i}/binding_gate.json"
                assert read(cur / f) == read(prev / f)
        reqs = list(cur.glob("*/response.json"))
        assert len(reqs) == len(list(prev.glob("*/response.json")))
        rows.append(
            dict(
                trial_id=str(prev.relative_to(ROOT)),
                requests=len(reqs),
                generations=len(x),
                effective=int(read(cur / "result.json")["effective"]),
            )
        )
write(ROOT / "integration.csv", rows)
save(dest.parent / "verified.json", dict(trials=len(rows), requests=sum(x["requests"] for x in rows)))
