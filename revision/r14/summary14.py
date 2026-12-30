"""Aggregate all five arms, symmetric exclusions, and actual spending. No generation or inference."""

import csv, json, sys, random
from collections import Counter, defaultdict
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def load(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def num(x):
    return int(x == "True") if x in ["True", "False"] else float(x)


def total(rows, key):
    return round(sum(num(r[key]) for r in rows), 8)


def compare(rows, key, other):
    data = {(r["k"], r["t"], r["arm"]): num(r[key]) for r in rows}
    delta = defaultdict(list)
    for (k, t, a), v in data.items():
        if a == "full":
            delta[(int(t.rsplit("_", 1)[1]) - 1) // 2].append(int(v - data[k, t, other]))
    # Adjacent spec pairs belong to the same topology. Use ratio-of-totals for unbalanced sensitivity subsets.
    agg = [(sum(d), len(d)) for _, d in sorted(delta.items())]
    n = sum(x[1] for x in agg)
    d = sum(x[0] for x in agg)
    gen = random.Random(24031)
    draws = []
    for _ in range(10000):
        z = gen.choices(agg, k=len(agg))
        draws.append(100 * sum(x for x, y in z) / sum(y for x, y in z))
    draws.sort()
    null = Counter({0: 1})
    for change, _ in agg:
        nxt = Counter()
        for x, v in null.items():
            nxt[x + change] += v
            nxt[x - change] += v
        null = nxt
    p = sum(v for x, v in null.items() if abs(x) >= abs(d)) / 2 ** len(agg)
    return dict(
        metric=key,
        other=other,
        clusters=len(agg),
        pairs=n,
        wins=sum(x == 1 for ds in delta.values() for x in ds),
        losses=sum(x == -1 for ds in delta.values() for x in ds),
        net=d,
        pp=round(100 * d / n, 4),
        lo=round(draws[249], 4),
        hi=round(draws[9749], 4),
        topology_swap_p=p,
    )


def aggregate(base, out, blocks, held=False):
    cfg = read(base / "qualify/protocol.json")
    out.mkdir(parents=True)

    def get(name):
        return [
            r
            for k in blocks
            for r in load(base / ("held_audit" if held else "audit_ok") / k / (name + ".csv"))
        ]

    trials = get("trials")
    gates = get("delivery")
    bills = get("calls")
    steps = get("steps")
    controls = get("control")
    assert len(trials) == sum(len(cfg["blocks"][k]["tasks"]) * 5 for k in blocks) and len(
        {(r["k"], r["t"], r["arm"]) for r in trials}
    ) == len(trials)
    assert len(controls) == sum(int(r["generations"]) for r in trials if r["arm"] == "equal_call")
    for x in gates:
        x["core_no_known_conflict"] = str(x["core"] == "True" and x["rail_status"] != "conflict")
        x["fixed_verified"] = str(x["core"] == "True" and x["rail_status"] == "covered")
    plans = cfg["blocks"]
    sets = {
        "all": lambda k, t: True,
        "no_prior_slot": lambda k, t: not plans[k]["origins"][t],
        "prior_slot": lambda k, t: bool(plans[k]["origins"][t]),
    }
    if held:
        sets = {"all": sets["all"]}
    for k in [] if held else blocks:
        sets["block_" + k] = lambda r, t, k=k: r == k
    summaries = []
    shipping = []
    contrasts = []
    categories = []
    spend = []
    for name, pred in sets.items():
        sub = [r for r in trials if pred(r["k"], r["t"])]
        gg = [r for r in gates if pred(r["k"], r["t"])]
        if not sub:
            continue
        for a in cfg["blocks"]["1"]["limits"]:
            rows = [r for r in sub if r["arm"] == a]
            drows = [r for r in gg if r["arm"] == a]

            def sm(k):
                return total(rows, k)

            eff = int(sm("effective"))
            fee = sm("cny")
            raw = int(sm("passed"))
            summaries.append(
                dict(
                    sample=name,
                    arm=a,
                    n=len(rows),
                    first=int(sm("first")),
                    raw=raw,
                    effective=eff,
                    filtered=int(sm("filtered")),
                    no_generation=sum(r["generations"] == "0" for r in rows),
                    planning=int(sm("prep")),
                    generation=int(sm("generations")),
                    tokens=int(sm("tokens")),
                    gen_tokens=int(sm("gen_tokens")),
                    prep_cny=sm("prep_cny"),
                    gen_cny=sm("gen_cny"),
                    total_cny=fee,
                    per_success=round(fee / eff, 8) if eff else None,
                    uncached_cny=sm("nocache"),
                    uncached_per_success=round(sm("nocache") / eff, 8) if eff else None,
                    cell_calls=int(sm("events")),
                )
            )
            if drows:
                shipping.append(
                    dict(
                        sample=name,
                        arm=a,
                        n=len(drows),
                        **{
                            field: int(total(drows, field))
                            for field in [
                                "complete",
                                "complete_pass",
                                "effective",
                                "core",
                                "strict",
                                "core_no_known_conflict",
                                "fixed_verified",
                            ]
                        },
                        conflict_on_core=sum(
                            r["core"] == "True" and r["rail_status"] == "conflict" for r in drows
                        ),
                    )
                )
            if a != "full" and name in ("all", "no_prior_slot", "prior_slot"):
                for key in ["first", "passed", "effective", "filtered"]:
                    contrasts.append(dict(sample=name, **compare(sub, key, a)))
        if name in ("all", "no_prior_slot"):
            for key in ("complete_pass", "core", "strict", "core_no_known_conflict"):
                contrasts.append(dict(sample=name, **compare(gg, key, "pure")))
    for a in cfg["blocks"]["1"]["limits"]:
        rs = [r for r in trials if r["arm"] == a]
        z = Counter(r["recovery"] for r in rs if r["recovery"])
        assert sum(z.values()) == total(rs, "passed") - total(rs, "first")
        categories.append(
            dict(
                arm=a,
                recovered=sum(z.values()),
                **{
                    c: z[c]
                    for c in [
                        "interface",
                        "electrical_or_model",
                        "wiring_or_mixed",
                        "format",
                        "generation",
                        "parse",
                    ]
                },
                name_excluded=int(total(rs, "passed") - total(rs, "effective")),
                additional_excluded=int(total(rs, "effective") - total(rs, "filtered")),
            )
        )
    for c in ["historic", "pilot", "live", "new_total", "all"]:
        group = [
            r
            for r in bills
            if r["source"] == c or (c == "new_total" and r["source"] != "historic") or c == "all"
        ]
        spend.append(
            dict(
                source=c,
                calls=len(group),
                tokens=int(total(group, "tokens")),
                cached=int(total(group, "cached")),
                cny=total(group, "cny"),
                nocache=total(group, "nocache"),
            )
        )
    # Count distinct requests paid in this study independently, including interrupted chunks.
    info = dict(
        decks=sum(r["deck"] == "True" for r in steps),
        controls=len(controls),
        trials=len(trials),
        attempts=len(steps),
        responses=len(bills),
    )
    if held or len(blocks) == 3:
        job = "held" if held else "main"
        assert (base / job / "done.json").is_file()
        new = {}
        all_ids = set()
        for f in (base / job).glob("**/response.json"):
            if f.parts[-2].split("_")[0] not in ["generation", "planning"]:
                continue
            src = f.relative_to(base).parts[0]
            if src != job:
                continue
            if not read(f.parent / "origin.json")["reused"]:
                r = read(f)
                new[r["id"]] = r["usage"]["total_tokens"]
        attr = set()
        for r in bills:
            folder = base / job / r["k"] / r["path"]
            item = read(folder / "response.json")
            assert item["id"] not in all_ids
            all_ids.add(item["id"])
            if r["source"] != "historic":
                attr.add(item["id"])
        assert (
            set(new) == attr and len(attr) == spend[-2]["calls"] and sum(new.values()) == spend[-2]["tokens"]
        ), (len(new), len(attr), len(set(new) - attr))
        info.update(
            new=len(new),
            tokens=sum(new.values()),
            estimated_cny=spend[-2]["cny"],
            archived=spend[0]["calls"],
            historical_estimate=spend[0]["cny"],
        )
    for key, rows in [
        ("summary", summaries),
        ("shipping", shipping),
        ("contrasts", contrasts),
        ("categories", categories),
        ("spending", spend),
        ("trials", trials),
        ("delivery", gates),
        ("attempts", steps),
        ("calls", bills),
        ("control", controls),
    ]:
        write(out / (key + ".csv"), rows)
    (out / "index.json").open("x").write(json.dumps(info, indent=2))
    print(info)


if __name__ == "__main__":
    aggregate(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:], sys.argv[2] == "held_results")
