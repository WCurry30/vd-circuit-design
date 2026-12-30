"""Paired prefix replay. Charge only new synthesis calls, account for archived plans separately."""

import sys
from time import perf_counter

from paired_stats import rows
from r2_common import CASES, R2, REQUEST, TASKS, read, save, table
from r3_symbols import R3, Catalog
from r3_synthesis import Timed, result, synth


def run():
    root = R3 / "prefix"
    root.mkdir()
    cat = Catalog()
    out = []
    seeds = read(R2 / "paired/protocol.json")["seeds"]
    save(
        root / "protocol.json",
        dict(
            model=REQUEST,
            seeds=seeds,
            plan="R2 paired full, frozen ranking and summary, k=2 vs k=3, alternating order",
            generation="fresh calls, same seed, no sizing, first joint pass or 3 attempts each",
            cap=24,
            latency="wall time from selected plan to early stop incl binding, API, scoring and IO. Excludes archived planning.",
        ),
    )
    for j, t in enumerate(TASKS):
        pool = read(R2 / "paired" / t / "full/candidates.json")
        for k in (3, 2) if j % 2 == 0 else (2, 3):
            best = max((x for x in pool["candidates"][:k] if "plan" in x), key=lambda x: x["score"])
            plan = best["plan"].copy()
            plan["elaborated_requirement"] = (
                "Original user requirement:\n"
                + CASES[t]["user_requirement"]
                + "\n\nPlanner elaboration:\n"
                + pool["summary"]
            )
            folder = root / f"k{k}" / t / "full"
            meter = Timed(root / f"k{k}", [t], ["full"], True)
            meter.cap = 3
            start = perf_counter()
            data = cat.parts(plan)
            h, error = synth(meter, t, "full", seeds[t], folder, plan, data)
            elapsed = perf_counter() - start
            save(folder / "history.json", h)
            r = result(t, "full", h, error)
            save(folder / "result.json", r)
            plans = [
                x
                for x in rows("revised2/calls.csv")
                if x["batch"] == "paired"
                and x["task"] == t
                and x["arm"] == "full"
                and x["stage"] == "planning"
                and int(x["ordinal"]) <= k + 1
            ]
            assert len(plans) == k + 1
            out.append(
                dict(
                    **r,
                    k=k,
                    choice=best["index"],
                    elapsed=elapsed,
                    plan_tokens=sum(int(p["tokens"]) for p in plans),
                    plan_cny=sum(float(p["estimate"]) for p in plans),
                    gen_tokens=sum(p["tokens"] for p in meter.log),
                )
            )
            save(folder / "comparison.json", out[-1])
    table(R3 / "prefix.csv", out)


if __name__ == "__main__" and sys.argv[1:] == ["--live"]:
    run()
