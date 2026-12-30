"""Read R21 and independently verified R22 data. Print descriptive paired comparisons."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

folder = Path(sys.argv[1])
old = folder.parent / "revised21"


def rows(name):
    with name.open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def write(name, g):
    with (folder / name).open("x", encoding="utf-8-sig", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=g[0])
        w.writeheader()
        w.writerows(g)


def bytrial(x):
    return x["k"], x["t"]


verified = json.loads((folder / "verified.json").read_text())
assert verified["replayed"] == 60
data = rows(folder / "trials.csv")
arms = ("full", "feedback", "reuse")
test = "active_option"
prior = {
    b: [
        x
        for x in rows(old / "combined/trials.csv")
        if x["arm"] == b and x["model"] == "v4"
    ]
    for b in arms
}
main = {**prior, test: data}
g = {b: {bytrial(x): int(x["effective"]) for x in a} for b, a in main.items()}
keys = sorted(g[test])
assert len(keys) == len(data) == 60 and all(sorted(v) == keys for v in g.values())
assert [sum(g[b].values()) for b in arms] == [46, 38, 30]
info = []
changes = []
for b, a in main.items():
    simple = {
        f: sum(int(x[f]) for x in a)
        for f in ("first", "raw", "effective", "generation", "tokens")
    }
    simple["planning"] = sum(int(x["planning"]) for x in a) if b != test else 60
    simple["arm"] = b
    simple["tokens_per_accepted"] = (
        round(simple["tokens"] / simple["effective"], 1)
        if simple["effective"]
        else None
    )
    info.append(simple)
    if b != test:
        counts = Counter((g[test][k], g[b][k]) for k in keys)
        net = counts[1, 0] - counts[0, 1]
        tasks = sorted({k[1] for k in keys})
        delta = [sum(g[test][k] - g[b][k] for k in keys if k[1] == t) for t in tasks]
        assert sum(delta) == net
        changes.append(
            dict(
                comparator=b,
                n=len(keys),
                both=counts[1, 1],
                only_new=counts[1, 0],
                only_prior=counts[0, 1],
                neither=counts[0, 0],
                net=net,
                delta_pp=round(net * 100 / len(keys), 1),
                tasks_higher=sum(v > 0 for v in delta),
                tasks_tied=delta.count(0),
                tasks_lower=sum(v < 0 for v in delta),
            )
        )
print(info)
print(changes)
write("comparison.csv", info)
write("pairs.csv", changes)
by_task = []
for t in sorted({k[1] for k in keys}):
    a = [x for x in data if x["t"] == t]
    by_task.append(
        dict(
            task=t,
            **{b: sum(g[b][k] for k in keys if k[1] == t) for b in g},
            **{
                f: sum(int(x[f]) for x in a)
                for f in (
                    "selected_active",
                    "expanded_active",
                    "accepted_active",
                    "generation",
                    "tokens",
                )
            },
        )
    )
write("per_task.csv", by_task)
helpers = []
for name in [
    "resistor_pair",
    "rc_branch",
    "parallel_rc",
    "voltage_follower",
    "opamp_feedback",
    "npn_stage",
    "nmos_stage",
]:
    helpers.append(
        dict(
            name=name,
            **{
                f: sum(name in r[f].split() for r in data)
                for f in ["selected", "expanded", "accepted_cells"]
            },
            instances=sum(x["expanded"].split().count(name) for x in data),
        )
    )
assert sum(x["instances"] for x in helpers) == verified["instances"]
write("by_helper.csv", helpers)
print(helpers)
