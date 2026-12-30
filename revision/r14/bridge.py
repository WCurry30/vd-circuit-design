"""Incremental replay. Only changed feedback after a flagged prior deck permits fresh generation."""

from check14 import ROOT, OUT, CASES, read, save, frozen, load, write
from r8_run import run_task, REQUEST
import r6_run, r8_cache, method12, revised_catalog, r9_audit, sys
from summary13bridge import aggregate
from mergebridge import build
import shutil

v = int(sys.argv[1])
assert v in [12, 13]
PREV = OUT / f"revised{v}"
BASE = ROOT / f"patch{v}"
job = "main" if v == 12 else "held"
new = []
permitted = {}
for row in load(ROOT / "checks/replay.csv"):
    if row["version"] != str(v) or row["affected"] != "1" or row["arm"] not in ["pure", "full"]:
        continue
    tid = row["trial_id"]
    permitted[tid] = min(int(row["attempt"]) + 1, permitted.get(tid, 4))
cap = sum(4 - i for i in permitted.values())
assert cap == (6 if v == 12 else 12), permitted
original = r8_cache.restored


def guarded(meter, folder, row, req):
    assert not (ROOT / "STOP").exists()
    tid = str(folder.parent.relative_to(BASE))
    n = row["ordinal"]
    slot = PREV / folder.relative_to(BASE) / "request.json"
    same = slot.is_file() and read(slot) == req
    if not same:
        assert row["stage"] == "generation" and permitted.get(tid, 4) <= n <= 3 and len(new) < cap, (tid, n)
        if slot.is_file():
            old = read(slot)
            assert dict(req, messages=old["messages"]) == old and req["messages"][0] == old["messages"][0]
        new.append(
            dict(
                trial_id=tid,
                attempt=n,
                reason="feedback changed" if slot.is_file() else "earlier stop invalidated",
            )
        )
    meter.read_only = same
    result = original(meter, folder, row, req)
    assert (result is not None) == same
    return result


def origin(path):
    o = read(path / "origin.json")
    if not o["reused"]:
        return path
    src = PREV / path.relative_to(BASE)
    assert OUT / o["path"] == src
    for f in ["request.json", "response.json", "meter.json", "timing.json"]:
        assert read(src / f) == read(path / f)
    return src


frozen()
method12.install()
r8_cache.ROOT = BASE
revised_catalog.ROOT = BASE
r8_cache.restored = guarded
if v == 13:
    CASES.update(read(PREV / "qualify/requirements.json"))
config = read(PREV / ("protocol.json" if v == 12 else "qualify/protocol.json"))
assert config["model"] == REQUEST
blocks = config["blocks"]
dest = BASE / job
if sys.argv[2] == "run":
    dest.mkdir()
    cat = r6_run.Catalog()
    r6_run.Catalog = lambda: cat
    shutil.copyfile(ROOT / "pricing.json", BASE / "pricing.json")
    save(BASE / "qualify/requirements.json", {t: CASES[t] for t in blocks["1"]["tasks"]})
    for k, p in blocks.items():
        p["origins"] = {t: [f"revised{v}/{job}/{k}"] for t in p["tasks"]}
    save(BASE / "qualify/protocol.json", config)
    save(BASE / "allowed.json", dict(cap=cap, first_possible=permitted))
    for k, p in blocks.items():
        (dest / k).mkdir()
        for t in p["tasks"]:
            run_task(dest / k, p, t)
            print("replayed", k, t, "new", len(new), flush=True)
    save(dest / "done.json", dict(new=new))
else:
    blocks = read(BASE / "qualify/protocol.json")["blocks"]
if sys.argv[2] in ("run", "audit"):
    r9_audit.config = lambda j, k: blocks[k]
    r9_audit.ROOT = BASE
    r9_audit.origin = origin
    for k in blocks:
        r9_audit.verify(k, "audit_ok" if v == 12 else "held_audit")
if not (BASE / "results/index.json").exists():
    aggregate(BASE, BASE / "results", list(blocks), v == 13)
if not (BASE / "unified/manifest.json").exists():
    build(BASE, BASE / "unified")
prev = {x["trial_id"]: x for x in load(PREV / "unified/trials.csv")}
rows = []
for r in load(BASE / "unified/trials.csv"):
    t = r["trial_id"]
    p = prev[t]
    before = read(PREV / t / "history.json")
    after = read(BASE / t / "history.json")
    updated = before != after
    rows.append(
        dict(
            trial_id=t,
            history_changed=int(updated),
            new_calls=int(r["calls"]) - int(r["historic"]),
            old_generations=p["generations"],
            new_generations=r["generations"],
            old_effective=p["effective"],
            new_effective=r["effective"],
            old_cny=p["cny"],
            new_cny=r["cny"],
        )
    )
write(BASE / "delta.csv", rows)
