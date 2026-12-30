from check14 import ROOT, SRC, frozen
from r8_run import REQUEST, CASES, read, save, run_task, LIMITS
import sys, subprocess, r8_cache, revised_catalog, method12
from concurrent.futures import ThreadPoolExecutor


def setup():
    frozen()
    import analog_loop, pure_binding
    from transfer14 import SCOPES

    assert SCOPES == read(ROOT / "qualify/scopes.json")
    for mod in (analog_loop, pure_binding):
        mod.FORMAL["public_topology_scope"].update(SCOPES)
    for name in ["check14.py", "qualify14.py", "run14.py"]:
        assert (ROOT / "source" / name).read_bytes() == (SRC / name).read_bytes()
    cfg = read(ROOT / "qualify/protocol.json")
    p = cfg["blocks"]["1"]
    cases = read(ROOT / "qualify/requirements.json")
    assert (
        REQUEST == cfg["model"] == "deepseek-ai/DeepSeek-V4-Flash"
        and p["cap"] == 230
        and list(cases) == p["tasks"]
        and not set(CASES) & set(cases)
    )
    assert all(set(p["orders"][t]) == set(LIMITS) and not p["origins"][t] for t in cases)
    r8_cache.ROOT = ROOT
    revised_catalog.ROOT = ROOT
    CASES.update(cases)
    method12.install()
    return p


def launch(p):
    base = ROOT / "held" / "1"
    base.mkdir(parents=True)

    def one(t):
        if (ROOT / "STOP").exists():
            return False
        with (base / (t + ".log")).open("x") as log:
            q = subprocess.run([sys.executable, "-B", __file__, t], stdout=log, stderr=subprocess.STDOUT)
        if q.returncode:
            (ROOT / "STOP").touch()
        print(t, q.returncode, flush=True)
        return q.returncode == 0

    with ThreadPoolExecutor(3) as pool:
        success = list(pool.map(one, p["tasks"]))
    assert all(success)
    save(base.parent / "done.json", dict(tasks=len(success)))


if __name__ == "__main__":
    p = setup()
    assert not (ROOT / "STOP").exists()
    if len(sys.argv) == 1:
        launch(p)
    else:
        t = sys.argv[1]
        assert t in p["tasks"]
        run_task(ROOT / "held" / "1", p, t)
