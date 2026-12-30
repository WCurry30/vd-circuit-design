"""Network-disabled integration replay from the standalone method, without slot selection."""

from method12 import install
from r8_run import OUT, read, run_task, save
from r9_summary import write
import r8_cache, r6_run

ROOT = OUT / "revised12"
dest = ROOT / "integration"
install()
assert not (ROOT / "STOP").exists()
orig = r8_cache.restored


def locked(meter, folder, row, req):
    assert meter.read_only
    meter.send = None
    result = orig(meter, folder, row, req)
    assert result is not None
    return result


r8_cache.ROOT = ROOT
r8_cache.restored = locked
cat = r6_run.Catalog()
r6_run.Catalog = lambda: cat
records = []
dest.mkdir()
for k, p in read(ROOT / "protocol.json")["blocks"].items():
    p["read_only"] = True
    (dest / k).mkdir()
    for t in p["tasks"]:
        p["origins"][t] = ["revised12/main/" + k]
        run_task(dest / k, p, t)
        for a in p["orders"][t]:
            prev = ROOT / "main" / k / t / a
            cur = dest / k / t / a
            assert read(prev / "result.json") == read(cur / "result.json")
            for name in ["bindings", "retrieved", "plan", "selection"]:
                if (cur / (name + ".json")).exists() or (prev / (name + ".json")).exists():
                    assert read(cur / (name + ".json")) == read(prev / (name + ".json"))
            x, y = [read(d / "history.json") for d in [cur, prev]]
            assert len(x) == len(y)
            for i, (u, v) in enumerate(zip(x, y), 1):
                assert u["deck"] == v["deck"] and u["passed"] == v["passed"]
                if u["deck"]:
                    f = f"attempt_{i}/binding_gate.json"
                    assert read(cur / f) == read(prev / f)
            slots = list(cur.glob("*/response.json"))
            assert len(slots) == len(list(prev.glob("*/response.json")))
            records.append(
                dict(
                    trial_id=str(prev.relative_to(ROOT)),
                    requests=len(slots),
                    generations=len(x),
                    passed=int(read(cur / "result.json")["effective"]),
                )
            )
write(ROOT / "integration.csv", records)
save(dest / "verified.json", dict(count=len(records), requests=sum(r["requests"] for r in records)))
