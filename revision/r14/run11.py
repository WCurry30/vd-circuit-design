"""Isolated patch comparison. Applies to an entire prompt class, including old successes."""

from r8_run import OUT, EXPERTS, RequestFilter, read, save, REQUEST, run_task
import r6_run, r8_cache, sys, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from upgrade import lowpass_template
from repair import update

ROOT = OUT / "revised11"
GROUP = sys.argv[1]
assert GROUP in ("main", "bias")
ORIGIN = read(ROOT / "lineage.json")
OLD = OUT / "revised9"
POLICY = read(ROOT / "policy.json")
SEL = read(ROOT / ("selection.json" if GROUP == "main" else "bias_selection.json"))
BASE = read(OLD / "protocol.json")
assert POLICY[GROUP] == sum(4 - v["start"] for v in SEL.values()) <= 30
assert REQUEST == BASE["model"] == "deepseek-ai/DeepSeek-V4-Flash"


class Filter(RequestFilter):
    @staticmethod
    def _template(topology):
        return lowpass_template(topology, RequestFilter._template)


original_advice = r6_run.advice


def guidance(folder, case, n):
    s = original_advice(folder, case, n)
    old = folder / f"attempt_{n - 1}/normalization.json"
    if not old.exists():
        return s
    dest = folder / f"generation_{n}"
    fn = dest / "diagnostics.json"
    notes = read(fn) if fn.exists() else {}
    revised, ev = update(
        read(old)["normalized"], case["user_requirement"], case["targets"], notes, GROUP == "bias"
    )
    if notes == revised:
        return s

    def form(d):
        return "\nRepair diagnostics for the last failed circuit:\n" + "\n".join(d.values()) if d else ""

    assert s == form(notes)
    if fn.exists():
        fn.rename(dest / "prior_diagnostics.json")
    save(fn, revised)
    save(dest / "action.json", dict(**ev, before=s, after=form(revised)))
    return form(revised)


restore = r8_cache.restored


def guarded(meter, folder, row, req):
    assert not (ROOT / "STOP").exists()
    tid = str(Path("main") / folder.parent.relative_to(ROOT / GROUP))
    src = OUT / ORIGIN[tid] / tid
    meter.reuse_roots = [str(src.parent.parent.relative_to(OUT))]
    n = row["ordinal"]
    sel = SEL[tid]
    must_reuse = row["stage"] == "planning" or n < sel["start"]
    meter.read_only = must_reuse
    if not must_reuse and n == sel["start"]:
        prev = read(src / folder.name / "request.json")
        act = read(folder / "action.json")
        assert act["plan"] == sel["plan"] and act["dropped"] == sel["dropped"]
        assert dict(req, messages=prev["messages"]) == prev and req["messages"][:-1] == prev["messages"][:-1]
        x, y = prev["messages"][-1]["content"], req["messages"][-1]["content"]
        assert x.endswith(act["before"]) and x != y and x[: len(x) - len(act["before"])] + act["after"] == y
    reply = restore(meter, folder, row, req)
    if reply is None:
        assert not must_reuse and n <= 3 and row["stage"] == "generation"
    return reply


def execute(k, t):
    p = BASE["blocks"][k]
    assert t in p["tasks"]
    p["origins"][t] = ["revised9/main/" + k]
    p["orders"][t] = [a for a in p["orders"][t] if f"main/{k}/{t}/{a}" in SEL]
    assert p["orders"][t] and ("equal_call" not in p["orders"][t] or "full" in p["orders"][t])
    r8_cache.ROOT = ROOT
    r8_cache.restored = guarded
    r6_run.advice = guidance
    EXPERTS["filter"] = Filter
    run_task(ROOT / GROUP / k, p, t)


def launch():
    jobs = sorted(set(tuple(tid.split("/")[1:3]) for tid in SEL))
    new = ROOT / GROUP
    new.mkdir()
    for k in ("1", "2", "3"):
        (new / k).mkdir()

    def one(job):
        k, t = job
        if (ROOT / "STOP").exists():
            return False
        with (new / k / (t + ".log")).open("x") as f:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), GROUP, k, t],
                stdout=f,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (ROOT / "STOP").touch()
        print(k, t, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=3) as pool:
        ok = list(pool.map(one, jobs))
    assert all(ok)
    save(ROOT / ("finished.json" if GROUP == "main" else "bias_done.json"), dict(jobs=jobs))


if __name__ == "__main__":
    if len(sys.argv) > 2:
        execute(*sys.argv[2:])
    else:
        launch()
