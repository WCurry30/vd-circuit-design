"""Isolated patch comparison. Applies to an entire prompt class, including old successes."""

from r8_run import OUT, EXPERTS, RequestFilter, read, save, REQUEST, run_task
import r6_run, r8_cache, sys, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from upgrade import lowpass_template, loop_notes
from probe import rows

ROOT = OUT / "revised10"
OLD = OUT / "revised9"
POLICY = read(ROOT / "policy.json")
SEL = read(ROOT / "selection.json")
BASE = read(OLD / "protocol.json")
assert POLICY["live_limit"] == sum(4 - v["start"] for v in SEL.values()) <= 70
assert REQUEST == BASE["model"] == "deepseek-ai/DeepSeek-V4-Flash"


class Filter(RequestFilter):
    @staticmethod
    def _template(topology):
        return lowpass_template(topology, RequestFilter._template)


original_advice = r6_run.advice


def guidance(folder, case, n):
    s = original_advice(folder, case, n)
    old = folder / f"attempt_{n - 1}/normalization.json"
    if old.exists():
        notes = loop_notes(rows(read(old)["normalized"]), case["user_requirement"])
        if notes:
            save(folder / f"generation_{n}/loop_notes.json", notes)
            s += "\nDC connectivity check (advisory):\n" + "\n".join(notes.values())
    return s


restore = r8_cache.restored


def guarded(meter, folder, row, req):
    assert not (ROOT / "STOP").exists()
    tid = str(folder.parent.relative_to(ROOT))
    n = row["ordinal"]
    sel = SEL[tid]
    must_reuse = row["stage"] == "planning" or n < sel["start"]
    meter.read_only = must_reuse
    if not must_reuse and n == sel["start"]:
        prev = read(OLD / folder.relative_to(ROOT) / "request.json")
        assert dict(req, messages=prev["messages"]) == prev
        if sel["reason"] == "loop":
            assert req["messages"][:-1] == prev["messages"][:-1]
            assert req["messages"][-1]["content"].startswith(
                prev["messages"][-1]["content"] + "\nDC connectivity check"
            )
        else:
            assert (
                req["messages"][1:] == prev["messages"][1:]
                and "C1 N1 OUT <calculate>" in req["messages"][0]["content"]
            )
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
    run_task(ROOT / "main" / k, p, t)


def launch():
    jobs = sorted(set(tuple(tid.split("/")[1:3]) for tid in SEL))
    new = ROOT / "main"
    new.mkdir()
    for k in {k for k, t in jobs}:
        (new / k).mkdir()

    def one(job):
        k, t = job
        if (ROOT / "STOP").exists():
            return False
        with (new / k / (t + ".log")).open("x") as f:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), k, t],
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
    save(ROOT / "finished.json", dict(jobs=jobs))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        execute(*sys.argv[1:])
    else:
        launch()
