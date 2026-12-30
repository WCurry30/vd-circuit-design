"""Preserve interrupted writes. Replay only slots whose API response and meter were durably saved."""

import shutil, sys
import r8_run
from r8_run import ROOT, read, save
from r8_batch import run

base_config = r8_run.config


def cache_config(job, k):
    cfg = base_config(job, k)
    if job == "main":
        for f in sorted(ROOT.glob("interrupted*/index.json"), reverse=True):
            for t in read(f).get(k, []):
                cfg["origins"][t].insert(0, "revised8/" + f.parent.name + "/cache/" + k)
    return cfg


def stage(label):
    dest = ROOT / label
    assert (ROOT / "STOP").exists() and not dest.exists()
    dest.mkdir()
    index = {}
    for log in sorted((ROOT / "main").glob("*/*.log")):
        d = log.with_suffix("")
        k = d.parent.name
        t = log.stem
        if (d / "meter.json").exists():
            continue
        for req in d.glob("*/*/request.json"):
            x = req.parent
            if (x / "response.json").exists():
                for name in ["origin.json", "timing.json", "meter.json"]:
                    assert (x / name).exists()
                assert (
                    read(x / "meter.json")["tokens"]
                    == read(x / "response.json")["usage"]["total_tokens"]
                )
                rel = x.relative_to(ROOT / "main")
                shutil.copytree(x, dest / "cache" / rel)
            else:
                assert not (x / "origin.json").exists() and not (x / "transport.json").exists()
        orig = dest / "raw" / k
        orig.mkdir(parents=True, exist_ok=True)
        d.rename(orig / t)
        log.rename(orig / log.name)
        index.setdefault(k, []).append(t)
    save(dest / "index.json", index)
    (ROOT / "STOP").rename(dest / "STOP")
    print(index, flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 2:
        stage(sys.argv[2])
    import r8_cache, r8_restore

    r8_cache.restored = r8_restore.restored
    r8_run.config = cache_config
    run(int(sys.argv[1]))
