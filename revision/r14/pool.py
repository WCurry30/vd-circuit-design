"""Post-hoc fixed-pool choice sensitivity, not new generation or an end-to-end result."""

from check14 import read, write, ROOT, OUT, frozen
from archive import ROOT as project
from r9_catalog import Catalog
from plan12 import choose, adapt
from revised_catalog import covered
import revised_catalog, json, sys
from statistics import mean
from collections import Counter

frozen()
revised_catalog.ROOT = ROOT
cat = Catalog()
ch = OUT / "revised8/choice"
dest = ROOT / sys.argv[1]
dest.mkdir()
records = []
out = []
summ = []
for item in read(ch / "protocol.json")["tasks"]:
    t = item["t"]
    layer = item["layer"]
    src = project / item["source"]
    old = read(src.parent / "candidates.json")["candidates"][:2]
    d = ch / "samples" / t / "pure/planning_1"
    request = read(d / "request.json")
    reply = read(d / "response.json")
    body = json.loads(request["messages"][1]["content"])
    s = reply["choices"][0]["message"]["content"].strip().upper()
    assert (
        request["messages"] == read(ch / "prompts" / (t + ".json"))
        and request["seed"] == item["seed"]
        and request["model"] == reply["model"]
    )
    assert all(body["options"][k] == old[item[k]]["data"] for k in ["A", "B"])
    valid = []
    errors = {}
    rs = [0.0, 0.0]
    ids = [[], []]
    complete = [0, 0]
    for i, c in enumerate(old):
        try:
            plan = adapt(c["data"])
        except (ValueError, TypeError, KeyError) as e:
            errors[i] = str(e)
            continue
        if len(plan["components"]) > 64:
            errors[i] = "too many parts"
            continue
        valid.append(dict(plan=plan, score=c["score"], index=i))
    winner, report = choose(valid, cat, body["requirement"])
    picks = dict(
        first=0,
        similarity=report.get("old"),
        llm=item.get(s) if s in ("A", "B") else None,
        feasible=report.get("new"),
    )
    gold = read(src)["golden_components"]
    for c in valid:
        i = c["index"]
        values = list(cat.parts(c["plan"]).values())
        parts = [x for x in values if x]
        rs[i] = mean(int(covered(g, parts)) for g in gold)
        ids[i] = [v["lib_id"] if v else None for v in values]
        complete[i] = int(bool(parts) and len(values) == len(parts))
    records.append(
        dict(
            task=t,
            layer=layer,
            old_id=reply["id"],
            source=str(item["source"]),
            scores=json.dumps([x["score"] for x in old]),
            indices=json.dumps(picks),
            gold=json.dumps(gold),
            libraries=json.dumps(ids),
            recall=json.dumps(rs),
            errors=json.dumps(errors),
            decisions=json.dumps(report),
        )
    )
    for rule, idx in picks.items():
        out.append(
            dict(
                task=t,
                layer=layer,
                rule=rule,
                selected=idx,
                valid=int(idx is not None and idx not in errors),
                complete=complete[idx] if idx is not None else 0,
                recall=rs[idx] if idx is not None else 0,
            )
        )
assert len(records) == 50 and len(out) == 200
for layer in ["board", "electrical"]:
    for rule in picks:
        sub = {r["task"]: r for r in out if r["rule"] == rule and r["layer"] == layer}
        ref = {r["task"]: r for r in out if r["rule"] == "similarity" and r["layer"] == layer}
        summ.append(
            dict(
                layer=layer,
                rule=rule,
                n=len(sub),
                valid=sum(r["valid"] for r in sub.values()),
                complete=sum(r["complete"] for r in sub.values()),
                recall=round(mean(r["recall"] for r in sub.values()), 7),
                different=sum(sub[t]["selected"] != ref[t]["selected"] for t in sub),
                wins=sum(sub[t]["recall"] > ref[t]["recall"] for t in sub),
                losses=sum(sub[t]["recall"] < ref[t]["recall"] for t in sub),
            )
        )
for key, rows in [("summaries", summ), ("choices", out), ("pools", records)]:
    write(dest / (key + ".csv"), rows)
print(Counter(x["errors"] for x in records))
