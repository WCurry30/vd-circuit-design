"""Isolated patch comparison. Applies to an entire prompt class, including old successes."""

from r8_run import OUT, EXPERTS, RequestFilter, read, save, REQUEST, run_task
import r6_run, r8_cache, sys, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from upgrade import lowpass_template
from repair import update

from facts12 import expected

ROOT = OUT / "revised12"
OLD = OUT / "revised11"
GROUP = sys.argv[1]
SEL = read(ROOT / (GROUP + "_selection.json"))
BASE = read(OLD / "protocol.json")
assert GROUP in ("ac", "planner")
assert sum(4 - v["start"] for v in SEL.values()) <= {"ac": 133, "planner": 42}[GROUP]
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


def expected_from_work(d, n):
    from facts12 import standard_feedback

    w = d / f"attempt_{n - 1}"
    if not (w / "score.json").exists():
        return None
    msg = standard_feedback(w, read(w / "score.json"))
    if (d / "selection.json").exists() and read(d / "selection.json"):
        msg = (
            msg.replace("in one Python code block", "inside the python field")
            + " Return the complete instances and python JSON object."
        )
    return msg


def guarded(meter, folder, row, req):
    assert not (ROOT / "STOP").exists()
    tid = str(Path("main") / folder.parent.relative_to(ROOT / GROUP))
    src = OLD / tid
    meter.reuse_roots = [str(src.parent.parent.relative_to(OUT))]
    n = row["ordinal"]
    sel = SEL[tid]
    if sel.get("quantity"):
        meter.reuse_roots.append("revised11/quantity/trials")
    must_reuse = row["stage"] == "planning" or n < sel["start"] or sel.get("quantity", False)
    meter.read_only = must_reuse
    if GROUP == "ac" and row["stage"] == "generation" and n > 1:
        fact = expected_from_work(folder.parent, n)
        if fact is not None:
            assert req["messages"][-1]["content"] == fact
        else:
            assert req["messages"][-1]["content"].startswith("Execution failed.")
        if n == sel["start"]:
            prev = read(src / folder.name / "request.json")
            assert (
                dict(req, messages=prev["messages"]) == prev and req["messages"][:-1] == prev["messages"][:-1]
            )
            assert req["messages"][-1]["content"] == expected(src, n) != prev["messages"][-1]["content"]
    reply = restore(meter, folder, row, req)
    if reply is None:
        assert not must_reuse and n <= 3 and row["stage"] == "generation"
    return reply


def execute(k, t):
    p = BASE["blocks"][k]
    assert t in p["tasks"]
    p["origins"][t] = ["revised11/main/" + k]
    p["orders"][t] = [a for a in p["orders"][t] if f"main/{k}/{t}/{a}" in SEL]
    assert p["orders"][t] and ("equal_call" not in p["orders"][t] or "full" in p["orders"][t])
    r8_cache.ROOT = ROOT
    r8_cache.restored = guarded
    r6_run.advice = guidance
    EXPERTS["filter"] = Filter
    if GROUP == "planner":
        from plan12 import install

        install()
    run_task(ROOT / GROUP / k, p, t)


def launch():
    jobs = sorted(set(tuple(tid.split("/")[1:3]) for tid in SEL))
    new = ROOT / GROUP
    new.mkdir(exist_ok=True)
    for k in ("1", "2", "3"):
        (new / k).mkdir(exist_ok=True)

    def one(job):
        k, t = job
        if (new / k / t / "records.json").is_file():
            return True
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

    with ThreadPoolExecutor(max_workers=5 if GROUP == "ac" else 2) as pool:
        ok = list(pool.map(one, jobs))
    assert all(ok)
    save(ROOT / (GROUP + "_done.json"), dict(jobs=jobs))


if __name__ == "__main__":
    if len(sys.argv) > 2:
        execute(*sys.argv[2:])
    else:
        launch()
