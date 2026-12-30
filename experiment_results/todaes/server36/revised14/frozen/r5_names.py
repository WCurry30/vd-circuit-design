"""Secondary interface sensitivity: preserve device order, attributes and each terminal incidence."""

import csv
from r5_rules import R5
from r2_common import table, read, statements
from paired_stats import bootstrap


def equivalent(a, b):
    if not a or not b:
        return None
    try:
        u, v = statements(a), statements(b)
    except ValueError:
        return None
    if not u or len(u) != len(v):
        return None
    direct = {"0": "0"}
    reverse = {"0": "0"}
    refs = {}
    inv = {}
    for x, y in zip(u, v):
        kind = x[0][0]
        n = {"Q": 3, "X": 5, "M": 4}.get(kind, 2)
        if y[0][0] != kind or x[1 + n :] != y[1 + n :] or len(x) != len(y):
            return None
        if refs.setdefault(x[0], y[0]) != y[0] or inv.setdefault(y[0], x[0]) != x[0]:
            return None
        for left, right in zip(x[1 : n + 1], y[1 : n + 1]):
            if direct.setdefault(left, right) != right or reverse.setdefault(right, left) != left:
                return None
    return {k: v for k, v in direct.items() if k != v}, {k: v for k, v in refs.items() if k != v}


def main():
    dest = R5 / "names"
    dest.mkdir()
    records = []
    scores = []
    contrasts = []
    for phase, key in [("continued/medium", "results"), ("heldout", "validation")]:
        with (R5 / key / "trials.csv").open(encoding="utf-8-sig") as f:
            trials = list(csv.DictReader(f))
        paired = {}
        tasks = sorted({x["task"] for x in trials})
        arms = sorted({x["arm"] for x in trials})
        for tr in trials:
            t, a = tr["task"], tr["arm"]
            src = R5 / phase / t / a
            h = read(src / "history.json")
            ok = tr["effective"] == "True"
            excluded = False
            if ok and len(h) > 1:
                for j in sorted({1, len(h) - 1}):
                    diff = equivalent(h[j - 1]["deck"], h[-1]["deck"])
                    change = bool(diff and any(diff))
                    x = src / f"attempt_{j}/score.json"
                    old = read(x).get("measured") if x.exists() else None
                    new = read(src / f"attempt_{len(h)}/score.json").get("measured")
                    excluded |= change
                    records.append(
                        dict(
                            sample=phase,
                            task=t,
                            arm=a,
                            earlier=j,
                            success=len(h),
                            interface_only=change,
                            net_names=diff[0] if diff else {},
                            device_names=diff[1] if diff else {},
                            before=old,
                            after=new,
                        )
                    )
            paired[t, a] = int(ok and not excluded)
        for a in arms:
            orig = sum(x["effective"] == "True" for x in trials if x["arm"] == a)
            clean = sum(paired[t, a] for t in tasks)
            fee = sum(float(x["cny"]) for x in trials if x["arm"] == a)
            scores.append(
                dict(
                    sample=phase,
                    arm=a,
                    n=len(tasks),
                    original=orig,
                    without_interface_only=clean,
                    per_success=round(fee / clean, 8) if clean else None,
                )
            )
            if a != "full":
                contrasts.append(
                    dict(
                        sample=phase,
                        other=a,
                        **bootstrap([(t, 100 * (paired[t, "full"] - paired[t, a])) for t in tasks]),
                    )
                )
    for name, items in [("transitions", records), ("summary", scores), ("contrasts", contrasts)]:
        table(dest / (name + ".csv"), items)
    print([x for x in records if x["interface_only"]])


if __name__ == "__main__":
    main()
