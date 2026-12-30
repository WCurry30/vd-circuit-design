"""Complete the development grid by exact archival reuse. No model calls."""

from r8_run import OUT, read, save

ROOT = OUT / "revised11"
BASE = read(OUT / "revised9/protocol.json")
SEL = read(ROOT / "selection.json")
ORIGIN = read(ROOT / "lineage.json")
from pathlib import Path
import shutil, sys
import r9_audit
from r9_summary import aggregate, load, write


def config(job, k):
    assert job == "main"
    p = read(ROOT / "protocol.json")["blocks"][k]
    p["origins"] = {t: ["revised9/main/" + k, "revised10/main/" + k] for t in p["tasks"]}
    return p


def assemble():
    assert (ROOT / "finished.json").exists() and not (ROOT / "STOP").exists()
    prev = ROOT / "previous"
    prev.mkdir()
    for name in ("delivery", "trials", "calls", "components", "attempts", "terminal"):
        kind = "diagnostics" if name == "terminal" else "unified"
        write(
            prev / (name + ".csv"),
            [
                x
                for source in ("revised9", "revised10")
                for x in load(OUT / source / kind / (name + ".csv"))
                if x["scope"] == "main" and ORIGIN[x["trial_id"]] == source
            ],
        )
    save(ROOT / "inputs/cases.json", read(OUT / "revised10/inputs/cases.json"))
    for tid in SEL:
        shutil.copytree(OUT / ORIGIN[tid] / tid, ROOT / "baseline" / tid)
    save(ROOT / "protocol.json", BASE)
    n = 0
    for k, p in BASE["blocks"].items():
        for t in p["tasks"]:
            task = Path("main") / k / t
            d = ROOT / task
            d.mkdir(exist_ok=True)

            meter = read(d / "meter.json") if (d / "meter.json").exists() else []
            for a in p["orders"][t]:
                tid = str(task / a)
                old = OUT / ORIGIN[tid] / task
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
                    orig.rename(path.parent / "inherited_origin11.json")
                    save(
                        orig,
                        dict(
                            reused=True,
                            path=str(Path(ORIGIN[tid]) / task / a / path.parent.name),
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
