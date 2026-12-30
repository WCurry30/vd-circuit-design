"""One isolated worker per trial. Fork before opening any catalog or network client."""

from r8_run import ROOT, read, save, execute
import os, sys, time, traceback
from pathlib import Path


def available():
    return (
        int(
            next(
                x.split()[1]
                for x in Path("/proc/meminfo").read_text().splitlines()
                if x.startswith("MemAvailable:")
            )
        )
        // 1024
    )


def run(limit):
    assert read(ROOT / "gate.json")["ok"]
    jobs = []
    active = {}
    for k, p in read(ROOT / "protocol.json")["blocks"].items():
        base = ROOT / "main" / k
        base.mkdir(exist_ok=True, parents=True)
        for t in p["tasks"]:
            if not (base / t / "meter.json").exists():
                jobs.append((k, t))
    while active or jobs:
        stop = (ROOT / "STOP").exists()
        if stop:
            jobs.clear()
        if jobs and len(active) < limit and available() > 2400:
            k, t = jobs.pop(0)
            base = ROOT / "main" / k
            assert not (base / t).exists()
            sys.stdout.flush()
            sys.stderr.flush()
            pid = os.fork()
            if not pid:
                with (base / (t + ".log")).open("x") as out:
                    os.dup2(out.fileno(), 1)
                    os.dup2(out.fileno(), 2)
                    try:
                        execute("main", k, t)
                    except BaseException:
                        (ROOT / "STOP").touch()
                        traceback.print_exc()
                        sys.stderr.flush()
                        os._exit(1)
                    sys.stdout.flush()
                    sys.stderr.flush()
                    os._exit(0)
            active[pid] = (k, t)
            time.sleep(1)
        for pid in list(active):
            ended, rc = os.waitpid(pid, os.WNOHANG)
            if ended:
                if rc:
                    (ROOT / "STOP").touch()
                print(*active.pop(pid), rc, available(), flush=True)
        time.sleep(0.4)
    if (ROOT / "STOP").exists():
        raise RuntimeError("check failed workers")
    assert len(list((ROOT / "main").glob("*/*/records.json"))) == 60
    save(ROOT / "main/done.json", dict(trials=300))


if __name__ == "__main__":
    run(int(sys.argv[1]))
