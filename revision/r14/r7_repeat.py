from r7_run import R7, EXPERTS, execute, read
from r7_filter import RequestFilter
from pathlib import Path
import subprocess, sys
from concurrent.futures import ThreadPoolExecutor


def main(stage):
    assert stage in ["repeat1", "repeat2"]
    root = R7 / stage
    root.mkdir()

    def worker(i):
        if (R7 / "STOP").exists():
            return False
        with (root / f"{i}.log").open("x") as f:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--one", stage, str(i)],
                stdout=f,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (R7 / "STOP").touch()
        print(stage, i, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(list(pool.map(worker, range(8))))
    from r7_run import save

    save(root / "complete.json", dict(count=8))


if __name__ == "__main__":
    assert read(R7 / "replication.json")["selected"] == read(R7 / "decision.json")["selected"]
    EXPERTS["filter"] = RequestFilter
    if sys.argv[1:2] == ["--one"]:
        execute(*sys.argv[2:])
    if sys.argv[1:] == ["--live"]:
        for stage in ["repeat1", "repeat2"]:
            main(stage)
