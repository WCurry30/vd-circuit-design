"""Development only. Same two generated plans, same replanner/cost. Remove the feasibility preference."""

from check14 import ROOT, OUT, read, write, frozen, load
from r6_audit import ledger, stats
from r8_run import run_task
from r9_summary import compare
from copy import deepcopy
import method12, r6_run, r8_cache, revised_catalog, plan12, sys

frozen()
method12.install()
base = ROOT / "patch12"
dest = ROOT / sys.argv[1]
dest.mkdir()
revised_catalog.ROOT = ROOT
r8_cache.ROOT = dest
previous = r8_cache.restored


def guard(meter, folder, row, req):
    assert meter.read_only
    meter.send = None
    return previous(meter, folder, row, req)


def semantic(valid, cat, req):
    top = max(valid, key=lambda x: x["score"])
    return top, dict(old=top["index"], new=top["index"], reason="similarity")


plan12.choose = semantic
r8_cache.restored = guard
cat = r6_run.Catalog()
r6_run.Catalog = lambda: cat
trials = []
allcost = []
diff = []
matched = []
prev = {r["trial_id"]: r for r in load(base / "unified/trials.csv")}
for k, p in read(base / "qualify/protocol.json")["blocks"].items():
    p = deepcopy(p)
    p["read_only"] = True
    p["orders"] = {t: ["full"] for t in p["tasks"]}
    d = dest / k
    d.mkdir()
    for t in p["tasks"]:
        tid = f"main/{k}/{t}/full"
        ref = base / tid
        p["origins"][t] = [str(ref.parent.parent.relative_to(OUT))] + [
            f"revised{i}/main/{k}" for i in (12, 11, 10, 9, 8)
        ]
        run_task(d, p, t)
        cur = d / t / "full"
        orig = read(ref / "decision.json")
        dec = read(cur / "decision.json")
        assert dec["new"] == orig["old"]
        assert read(cur / "candidates.json")["candidates"] == read(ref / "candidates.json")["candidates"]
        rec = read(cur / "result.json")
        n = rec["generations"]
        active = orig["new"] != orig["old"]
        if not active:
            assert rec == read(ref / "result.json")
        before = int(prev[tid]["effective"])
        after = int(rec["effective"])
        trials.extend(
            [dict(k=k, t=t, arm=a, effective=b) for a, b in [("full", before), ("similarity", after)]]
        )
        gate = cur / f"attempt_{n}/binding_gate.json"
        gate = read(gate) if gate.is_file() else {}
        diff.append(
            dict(
                trial_id=tid,
                changed_pick=int(active),
                full=before,
                similarity=after,
                generations=n,
                core=int(after and gate.get("core", False)),
            )
        )
        for f in sorted(cur.glob("*/response.json")):
            o = read(f.parent / "origin.json")
            assert o["reused"]
            src = OUT / o["path"]
            assert all(
                read(src / j) == read(f.parent / j) for j in ["request.json", "response.json", "meter.json"]
            )
            matched.append(
                dict(trial_id=tid, slot=f.parent.name, source=o["path"], response_id=read(f)["id"])
            )
    allcost += ledger(d, p)
assert len({r["response_id"] for r in matched}) == len(matched) == len(allcost)
write(dest / "pairs.csv", diff)
write(dest / "sources.csv", matched)
report = dict(
    **compare(trials, "effective", "similarity"),
    **stats(allcost),
    effective=sum(d["similarity"] for d in diff),
    core=sum(d["core"] for d in diff),
    new_calls=0,
)
write(dest / "summary.csv", [report])
print(report)
