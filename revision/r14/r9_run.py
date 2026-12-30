"""Frozen model contract; issue only changed requests in staged arms or first-pass heldout."""

from r8_run import ROOT, CASES, read, save, run_task, OUT, REQUEST
from pathlib import Path
import subprocess, sys, shutil
from concurrent.futures import ThreadPoolExecutor


def config(job, k):
    assert ROOT.name == "revised9" and (ROOT / "frozen").is_dir()
    if job == "held":
        extra = read(ROOT / "qualify/requirements.json")
        assert set(extra).isdisjoint(CASES)
        CASES.update(extra)
        return read(ROOT / "held_protocol.json")
    assert job == "main"
    p = read(ROOT / "protocol.json")["blocks"][k]
    p["origins"] = {t: ["revised8/main/" + k] for t in p["tasks"]}
    return p


def execute(job, k, t):
    p = config(job, k)
    root = ROOT / job / k
    if job == "main":
        [s] = [s for s in read(ROOT / "scope.json")["slots"] if (s["k"], s["t"]) == (k, t)]
        p["orders"][t] = [a for a in p["orders"][t] if a in s["arms"]]
    assert (
        not (ROOT / "STOP").exists()
        and t in p["tasks"]
        and REQUEST == read(ROOT / "protocol.json")["model"]
    )
    run_task(root, p, t)


def assemble():
    assert ROOT.name == "revised9"
    for k in ("1", "2", "3"):
        p = config("main", k)
        for t in p["tasks"]:
            d = ROOT / "main" / k / t
            d.mkdir(exist_ok=True)
            prior = OUT / "revised8/main" / k / t
            meter = read(d / "meter.json") if (d / "meter.json").exists() else []
            reused = []
            for a in p["orders"][t]:
                if (d / a).is_dir():
                    continue
                shutil.copytree(prior / a, d / a)
                reused.append(a)
                for path in (d / a).glob("*/response.json"):
                    orig = path.parent / "origin.json"
                    orig.rename(path.parent / "r8_origin.json")
                    save(
                        orig,
                        dict(
                            reused=True,
                            path=str((prior / a / path.parent.name).relative_to(OUT)),
                            why="unchanged arm",
                        ),
                    )
            meter.extend(r for r in read(prior / "meter.json") if r["arm"] in reused)
            for name, obj in [
                ("meter", meter),
                ("records", [read(d / a / "result.json") for a in p["orders"][t]]),
            ]:
                f = d / (name + ".json")
                if f.exists():
                    f.rename(d / ("delta_" + f.name))
                save(f, obj)
    save(ROOT / "main/done.json", dict(trials=300))


def launch(job):
    if job == "main":
        pairs = [(x["k"], x["t"]) for x in read(ROOT / "scope.json")["slots"]]
    else:
        assert job == "held" and (ROOT / "results/index.json").exists()
        pairs = [("1", t) for t in read(ROOT / "held_protocol.json")["tasks"]]
    d = ROOT / job
    d.mkdir()
    for k in set(k for k, t in pairs):
        (d / k).mkdir()

    def one(item):
        k, t = item
        if (ROOT / "STOP").exists():
            return False
        with (d / k / (t + ".log")).open("x") as log:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), job, k, t],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (ROOT / "STOP").touch()
        print(k, t, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert all(list(pool.map(one, pairs)))
    if job == "main":
        assemble()
    else:
        save(d / "done.json", dict(tasks=len(pairs)))


if __name__ == "__main__":
    if len(sys.argv) == 2:
        launch(sys.argv[1])
    else:
        execute(*sys.argv[1:])
