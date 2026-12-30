"""Stage just the prior development evidence needed by probe.py, plus original changed responses."""

from pathlib import Path
import shutil, sys
from probe import read, load, write


def main(root):
    old = root.parent / "revised9"
    dest = root / "baseline"
    dest.mkdir()
    for key in ["inputs", "unified", "diagnostics"]:
        (dest / key).mkdir()
    for name in ["trials", "delivery"]:
        shutil.copyfile(root / "previous" / (name + ".csv"), dest / "unified" / (name + ".csv"))
    write(dest / "unified/attempts.csv", load(old / "unified/attempts.csv"))
    shutil.copyfile(root / "previous/terminal.csv", dest / "diagnostics/terminal.csv")
    shutil.copyfile(old / "diagnostics/gaps.csv", dest / "diagnostics/gaps.csv")
    shutil.copyfile(old / "inputs/cases.json", dest / "inputs/cases.json")
    sel = read(root / "selection.json")
    for row in load(dest / "unified/trials.csv"):
        tid = row["trial_id"]
        assert tid.startswith("main/")
        source = old / tid
        for rel in ["history.json", "generation_1/request.json", "plan.json"]:
            if not (source / rel).is_file():
                continue
            path = dest / tid / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / rel, path)
        if tid in sel:
            for n in range(sel[tid]["start"], int(row["generations"]) + 1):
                path = Path("generation_" + str(n))
                (dest / tid / path).mkdir(parents=True, exist_ok=True)
                for filename in ["request.json", "response.json", "meter.json"]:
                    shutil.copyfile(source / path / filename, dest / tid / path / filename)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
