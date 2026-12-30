"""Complete the development grid by exact archival reuse. No model calls."""

from run10 import BASE, ROOT, OLD, SEL, read, save
from pathlib import Path
import shutil, sys
import r9_audit
from r9_summary import aggregate, load, write


def config(job, k):
    assert job == "main"
    p = read(ROOT / "protocol.json")["blocks"][k]
    p["origins"] = {t: ["revised9/main/" + k] for t in p["tasks"]}
    return p


def assemble():
    assert (ROOT / "finished.json").exists() and not (ROOT / "STOP").exists()
    prev = ROOT / "previous"
    prev.mkdir()
    for name in ("delivery", "trials", "calls", "components"):
        write(
            prev / (name + ".csv"),
            [r for r in load(OLD / "unified" / (name + ".csv")) if r["scope"] == "main"],
        )
    for name in ("summary", "categories", "contrasts"):
        shutil.copyfile(OLD / "results" / (name + ".csv"), prev / (name + ".csv"))
    write(prev / "terminal.csv", [r for r in load(OLD / "diagnostics/terminal.csv") if r["scope"] == "main"])
    save(ROOT / "inputs/cases.json", read(OLD / "inputs/cases.json"))
    save(ROOT / "protocol.json", BASE)
    n = 0
    for k, p in BASE["blocks"].items():
        for t in p["tasks"]:
            task = Path("main") / k / t
            d = ROOT / task
            d.mkdir(exist_ok=True)
            old = OLD / task
            meter = read(d / "meter.json") if (d / "meter.json").exists() else []
            for a in p["orders"][t]:
                tid = str(task / a)
                if tid in SEL:
                    h = read(d / a / "history.json")
                    original = read(old / a / "history.json")
                    start = SEL[tid]["start"]
                    assert len(h) >= start and [x["deck"] for x in h[: start - 1]] == [
                        x["deck"] for x in original[: start - 1]
                    ]
                    for name in ("plan", "bindings", "retrieved"):
                        if (old / a / (name + ".json")).exists():
                            assert read(old / a / (name + ".json")) == read(d / a / (name + ".json"))
                    continue
                shutil.copytree(old / a, d / a)
                n += 1
                for path in (d / a).glob("*/response.json"):
                    orig = path.parent / "origin.json"
                    orig.rename(path.parent / "r9_origin.json")
                    save(
                        orig,
                        dict(
                            reused=True,
                            path=str(Path("revised9") / task / a / path.parent.name),
                            why="unaffected trial",
                        ),
                    )
                meter.extend(x for x in read(old / "meter.json") if x["arm"] == a)
            for name, data in [
                ("meter", meter),
                ("records", [read(d / a / "result.json") for a in p["orders"][t]]),
            ]:
                f = d / (name + ".json")
                if f.exists():
                    f.rename(d / ("partial_" + name + ".json"))
                save(f, data)
    assert n == 300 - len(SEL)
    save(ROOT / "main/done.json", dict(archived_trials=n))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        assemble()
    r9_audit.ROOT = ROOT
    r9_audit.config = config
    for k in sys.argv[1:] or ["1", "2", "3"]:
        r9_audit.verify(k, "audit_ok")
    aggregate(ROOT, ROOT / "results", ["1", "2", "3"])
