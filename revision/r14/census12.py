from r8_run import OUT, read
from r9_catalog import Catalog, role
from r3_symbols import bindings_for
from r8_rules import rail_plan
from r9_summary import write
import json

base = OUT / "revised11"
root = OUT / "revised12"
cat = Catalog()
old = read(base / "quantity/policy.json")["source"]
cases = read(base / "inputs/cases.json")
rows = []
for f in sorted((base / "main").glob("*/*/full/candidates.json")):
    tid = str(f.parent.relative_to(base))
    t = f.parent.parent.name
    if tid == old:
        f = base / "quantity/trials" / t / "full/candidates.json"
    j = read(f)
    ds = []
    for c in j["candidates"]:
        if "plan" not in c:
            continue
        plan = c["plan"]
        parts = cat.parts(plan)
        bc = bindings_for(plan["components"], parts)
        rail = rail_plan(plan, cases[t]["user_requirement"])
        missed = [(v["search_query"], role(v)) for v in plan["components"] if not parts[v["uid"]]]
        ids = [p["lib_id"] if p else "-" for p in parts.values()]
        record = dict(
            trial_id=tid,
            index=c["index"],
            current=int(c["index"] == j["selected"]),
            score=c["score"],
            miss=missed,
            ids=ids,
            roles=[b["spice_prefix"] for b in bc],
            rail=rail,
        )
        rows.append({k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in record.items()})
        ds.append(record)
        if record["current"]:
            assert parts == read(f.parent / "retrieved.json")
    if len(ds) == 2:
        b, a = sorted(ds, key=lambda x: x["current"])
        if a["miss"] or (
            a["rail"]["planned"] != b["rail"]["planned"] and a["rail"]["source"] == "requirement"
        ):
            print(
                tid[5:-5],
                a["miss"],
                a["ids"],
                a["rail"]["planned"],
                "=>",
                b["miss"],
                b["ids"],
                b["rail"]["planned"],
            )
write(root / "lookup.csv", rows)
