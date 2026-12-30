"""Read-only development diagnostics and held-out cost allocation from distinct metered replies."""

from pathlib import Path
from collections import Counter
from summary14 import load, write
import sys


def run(base, out):
    out.mkdir()
    stages = []
    gates = []
    count = []
    for version, un in [("r12", base / "checks/r12"), ("r14", base / "unified")]:
        for a in ["full", "pure"]:
            replies = [x for x in load(un / "calls.csv") if x["arm"] == a]
            group = Counter()
            price = Counter()
            tokens = Counter()
            for c in replies:
                label = (
                    "synthesis"
                    if c["stage"] == "generation"
                    else (
                        "autonomous_choice"
                        if a == "pure"
                        else (
                            "elaboration"
                            if c["ordinal"] == "1"
                            else "candidate_" + str(int(c["ordinal"]) - 1)
                        )
                    )
                )
                price[label] += float(c["estimated_cny"])
                group[label] += 1
                tokens[label] += int(c["tokens"])
            for key in group:
                stages.append(
                    dict(
                        version=version,
                        arm=a,
                        stage=key,
                        calls=group[key],
                        tokens=tokens[key],
                        cny=round(price[key], 8),
                        pct=round(price[key] * 100 / sum(price.values()), 3),
                    )
                )
            rows = [r for r in load(un / "delivery.csv") if r["arm"] == a and int(r["effective"])]
            losses = Counter()
            for r in rows:
                k = (
                    "core_failed"
                    if not int(r["core"])
                    else "generic_only"
                    if not int(r["strict"])
                    else "incomplete_declaration"
                    if not int(r["complete"])
                    else "strict_all"
                )
                losses[k] += 1
                gates.append(
                    dict(
                        version=version,
                        arm=a,
                        trial_id=r["trial_id"],
                        bucket=k,
                        missing=r["missing"],
                        issues=r["issues"],
                    )
                )
            count.append(
                dict(
                    version=version,
                    arm=a,
                    effective=len(rows),
                    **{
                        k: losses[k]
                        for k in ("core_failed", "generic_only", "incomplete_declaration", "strict_all")
                    },
                )
            )
    for key, rows in [("stage_costs", stages), ("breakdown", gates), ("delivery_counts", count)]:
        write(out / (key + ".csv"), rows)


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
