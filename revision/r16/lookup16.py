"""Turn off only the original lexical trigger registry. Keep structural guards and selected plans."""

from run16 import ROOT, LAST, DEV, PRO, read, install, r6_run
from plan12 import adapt
from revised_catalog import covered
from r9_summary import write, load
from statistics import mean
import json

install()
on, off = r6_run.Catalog(), r6_run.Catalog()
assert on.original.enable_exact_match and off.original.enable_exact_match
off.original.enable_exact_match = False
rows = []
summary = []
details = []


def evaluate(pop, t, k, plan, ids, gold):
    scores = []
    retr = []
    for c in (on, off):
        values = list(c.parts(plan).values())
        available = [x for x in values if x]
        scores.append(mean(int(covered(g, available)) for g in gold))
        retr.append([x["lib_id"] if x else None for x in values])
    assert retr[0] == ids, (pop, t, k, ids, retr[0])
    assert len(ids) == len(plan["components"])
    for part, x, y in zip(plan["components"], *retr):
        details.append(
            dict(
                pop=pop,
                t=t,
                k=k,
                uid=part["uid"],
                query=part["search_query"],
                on=x,
                off=y,
                changed=int(x != y),
            )
        )
    rows.append(
        dict(
            pop=pop,
            t=t,
            k=k,
            on=scores[0],
            off=scores[1],
            gold=json.dumps(gold),
            changed=int(retr[0] != retr[1]),
        )
    )


layers = {r["task"]: r["layer"] for r in load(LAST / "contrast/archive_pool.csv")}
for item in read(LAST / "contrast/archive_sources.json"):
    if item["mode"] != "full":
        continue
    t = item["task"]
    idx = item["decision"]["new"]
    gold = item["gold"]
    plan = adapt(item["candidates"][idx]["data"])
    evaluate("fixed_pool_" + layers[t], t, "archive", plan, item["ids"], gold)
    if layers[t] == "electrical":
        for k in PRO["blocks"]:
            d = DEV / "main" / k / t / "full"
            p = read(d / "plan.json")
            data = read(d / "retrieved.json")
            evaluate("dev_electrical", t, k, p, [v["lib_id"] if v else None for v in data.values()], gold)
assert len(rows) == 110
for pop in sorted({r["pop"] for r in rows}):
    g = [r for r in rows if r["pop"] == pop]
    q = [r for r in details if r["pop"] == pop]
    summary.append(
        dict(
            pop=pop,
            n=len(g),
            on=mean(x["on"] for x in g),
            off=mean(x["off"] for x in g),
            wins=sum(x["on"] > x["off"] for x in g),
            losses=sum(x["on"] < x["off"] for x in g),
            any_changed=sum(x["changed"] for x in g),
            queries=len(q),
            changed=sum(x["changed"] for x in q),
        )
    )
print(summary)
d = ROOT / "lookup"
d.mkdir()
for name, data in [("lookup", summary), ("lookup_trials", rows), ("lookup_parts", details)]:
    write(d / (name + ".csv"), data)
