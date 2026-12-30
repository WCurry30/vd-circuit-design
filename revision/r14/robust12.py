"""Recompute every rank from archived candidates. Stress changes in order, IDs and missing roles."""

import copy, statistics, time
from r8_run import OUT, read, save
from r9_catalog import Catalog
from plan12 import choose, adapt
from r9_summary import write, load

base = OUT / "revised11"
root = OUT / "revised12"
cat = Catalog()
cases = read(base / "inputs/cases.json")
rows = []
for row in load(root / "ranking.csv"):
    tid = row["trial_id"]
    _, k, t, a = tid.split("/")
    folder = base / tid
    if int(row["zero"]):
        folder = base / "quantity/trials" / t / a
    c = read(folder / "candidates.json")["candidates"]
    req = cases[t]["user_requirement"]
    i = int(row["new"])
    j = int(row["old"])
    expected = root / "planner" / k / t / a
    if not expected.exists():
        expected = folder
    assert i == read(expected / "candidates.json")["selected"]
    assert cat.parts(c[i]["plan"]) == read(expected / "retrieved.json")
    winner, rep = choose(c, cat, req)
    assert winner["index"] == i
    alt = copy.deepcopy(c)
    for x in alt:
        x["plan"]["components"].reverse()
    assert choose(alt, cat, req)[0]["index"] == i
    if c[0]["score"] != c[1]["score"]:
        assert choose(c[::-1], cat, req)[0]["index"] == i
    times = []
    for _ in range(3):
        st = time.perf_counter()
        cat.parts(c[j]["plan"])
        t1 = time.perf_counter()
        pick = choose(c, cat, req)[0]
        cat.parts(pick["plan"])
        t2 = time.perf_counter()
        times.append(((t1 - st) * 1000, (t2 - t1) * 1000))
    rows.append(
        dict(
            trial_id=tid,
            changed=int(i != j),
            tie=int(c[0]["score"] == c[1]["score"]),
            before_ms=statistics.median(x[0] for x in times),
            after_ms=statistics.median(x[1] for x in times),
        )
    )
checks = []
for num in [2, 3, 4, 5, 6, 8, 10]:

    def item(q, n, **p):
        return dict(uid="opaque" + str(n), search_query=q, quantity=1, parameters=p)

    def wrap(*cs):
        return dict(components=list(cs))

    def pick(a, b):
        return choose(
            [dict(plan=x, score=1 - i / 10, index=i) for i, x in enumerate([a, b])],
            cat,
            "Connect a passive network.",
        )[0]["index"]

    bad = item("Connector", 0, pin_count=num, pins=num + 1)
    good = item("Connector", 0, pin_count=num)
    r = item("Resistor", 1)
    cap = item("Capacitor", 2)
    a = wrap(bad, r, cap)
    b = wrap(good, r, cap)
    assert pick(a, wrap(good, r)) == 0 and pick(b, a) == 0
    assert pick(wrap(good, r, cap, item("Net Label", 3)), b) == 0
    assert len(adapt(wrap(dict(good, quantity=0), r))["noninstalled"]) == 1
    for val in [-1, False, 0.0, "-0"]:
        try:
            adapt(wrap(dict(good, quantity=val), r))
        except ValueError:
            continue
        raise AssertionError("bad quantity accepted")
    checks.append(dict(pins=num, missing_capacitor_rejected=True, no_label_reward=True, quantity=True))
write(root / "robust.csv", rows)
save(root / "stress.json", checks)
print(
    len(rows),
    sum(r["tie"] for r in rows),
    *[statistics.median(x[k] for x in rows) for k in ["before_ms", "after_ms"]],
)
