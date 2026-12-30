"""Frozen V4 Flash, three repeats of 20 original tasks. Historical trials remain development data."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys, random, subprocess
from r7_run import R7, SRC, OUT, CASES, save, read, REQUEST, EXPERTS
from r7_filter import RequestFilter
from r6_run import run_task, LIMITS, CELLS
from r8_cache import ROOT
from pilot_revised import PROVIDER

EXPERTS["filter"] = RequestFilter


def setup():
    assert read(ROOT / "regression/done.json")["decks"] == 155
    old = read(SRC / "protocol.json")["seeds"]
    early = read(OUT / "revised4/paired/protocol.json")["seeds"]
    rep = read(R7 / "design.json")["seeds"]
    assert set(early).isdisjoint(old) and len(CASES) == 20
    rng = random.Random(81278)
    blocks = {}
    arms = list(LIMITS)
    for k in range(1, 4):
        seeds = {}
        origins = {}
        orders = {}
        offsets = {}
        for j, t in enumerate(sorted(CASES)):
            seed = 28110000 + k * 1000 + 10 * j
            roots = []
            offset = 5
            if k == 1 and t in early:
                seed = early[t]
                roots = ["revised4/paired"]
            if t in old:
                if k == 1:
                    seed = old[t]
                    roots = ["revised6/catalog_patch/medium", "revised6/medium", "revised5/medium"]
                    offset = 0
                else:
                    key = "repeat" + str(k - 1)
                    seed = rep[key][t]
                    roots = ["revised7/" + key + "/" + a for a in ("pure", "full")]
            order = arms.copy()
            rng.shuffle(order)
            orders[t] = order
            seeds[t] = seed
            origins[t] = roots
            offsets[t] = offset
        blocks[str(k)] = dict(
            tasks=sorted(CASES),
            orders=orders,
            seeds=seeds,
            origins=origins,
            control_offset=offsets,
            cap=20 * sum(map(sum, LIMITS.values())),
        )
    pilot = {
        "1": {
            "eda_024": ["reuse", "feedback"],
            "eda_203": ["feedback", "reuse"],
            "eda_010": ["pure", "full"],
        },
        "2": {"eda_010": ["full", "pure"]},
        "3": {"eda_016": ["pure"], "eda_210": ["full"]},
    }
    policy = dict(
        provider=PROVIDER,
        model=REQUEST,
        limits=LIMITS,
        cells=CELLS,
        blocks=blocks,
        pilot=pilot,
        development=sorted(set(early) | set(old)),
        sample="20 original development tasks, three preassigned slots per task. Reuse all exact requests in designated historic slots, including pilot. Never count these as independent fresh experiments. Report no-prior-slot sensitivity.",
        budget="3 generation attempts each. Stop on first raw joint pass. Count all trials including planning failures. Equal_call shares Full preparation only, independent samples of unchanged initial prompt. For R6 matched trials keep prior paired seeds but separate responses. Else offset seeds by 5. Standalone cost charges both preparations. New spend excludes reused responses and duplicate prep.",
        endpoints="Report raw, effective (exclude reference-only recoveries against first or previous), extra interface exclusion (ordered bijective wire/reference changes), repair categories, actual calls, tokens, estimated CNY with and without cache. Paired contrasts grouped by task. Core KiCad and rail agreement separately.",
        stop="Stop on transport, usage or model anomaly. Preserve paid replies. No model switch. Each task arm bounded by limits. No held-out tasks.",
        gate="Before main batch: replay old decks, no losses. Pure selection reaches synthesis in pilot. Verify template and PySpice initialization in affected requests. No changes based on pass rates.",
    )
    save(ROOT / "protocol.json", policy)
    save(ROOT / "pricing.json", read(R7 / "pricing.json"))


def config(job, k):
    cfg = read(ROOT / "protocol.json")
    p = cfg["blocks"][k]
    for t, aa in cfg["pilot"][k].items():
        if job == "pilot":
            p["orders"][t] = aa
        else:
            p["origins"][t].insert(0, "revised8/pilot/" + k)
    return p


def execute(job, k, t):
    root = ROOT / job / k
    p = config(job, k)
    if job == "pilot":
        assert t in read(ROOT / "protocol.json")["pilot"][k]
    if job == "main":
        assert read(ROOT / "gate.json")["ok"]
    assert t in p["tasks"] and not (ROOT / "STOP").exists()
    run_task(root, p, t)


def launch(job, workers):
    cfg = read(ROOT / "protocol.json")
    jobs = []
    for k, p in cfg["blocks"].items():
        root = ROOT / job / k
        root.mkdir(parents=True, exist_ok=True)
        tasks = sorted(cfg["pilot"][k]) if job == "pilot" else p["tasks"]
        for t in tasks:
            if not (root / t / "meter.json").exists():
                jobs.append((k, t))

    def one(pair):
        k, t = pair
        if (ROOT / "STOP").exists():
            return False
        with (ROOT / job / k / (t + ".log")).open("x") as log:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--one", job, k, t],
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (ROOT / "STOP").touch()
        print(k, t, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=workers) as pool:
        assert all(list(pool.map(one, jobs)))
    save(ROOT / job / "done.json", {"completed": len(jobs)})


if __name__ == "__main__":
    if sys.argv[1] == "--setup":
        setup()
    elif sys.argv[1] == "--one":
        execute(*sys.argv[2:])
    elif sys.argv[1] in ["pilot", "main"]:
        launch(sys.argv[1], int(sys.argv[2]))
