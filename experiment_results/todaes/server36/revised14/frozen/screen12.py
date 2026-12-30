from r8_run import OUT, read, save
from r9_summary import write
from r9_catalog import Catalog
from plan12 import choose

root = OUT / "revised12"
old = OUT / "revised11"
cat = Catalog()
cases = read(old / "inputs/cases.json")
zero = read(old / "quantity/policy.json")["source"]
sel = {}
records = []
for f in sorted((old / "main").glob("*/*/full/candidates.json")):
    tid = str(f.parent.relative_to(old))
    t = f.parent.parent.name
    if tid == zero:
        f = old / "quantity/trials" / t / "full/candidates.json"
    j = read(f)
    valid = [c for c in j["candidates"] if "plan" in c]
    winner, log = choose(valid, cat, cases[t]["user_requirement"])
    assert log["old"] == j["selected"]
    records.append(dict(trial_id=tid, zero=int(tid == zero), **log))
    if log["new"] != log["old"] or tid == zero:
        print("SWITCH", tid, log)
        for a in ("full", "equal_call"):
            sel[tid.rsplit("/", 1)[0] + "/" + a] = dict(
                branch="planner",
                start=1,
                quantity=tid == zero and log["new"] == log["old"],
                reason="zero" if tid == zero else log["reason"],
            )
assert len(records) == 60
write(root / "ranking.csv", records)
save(root / "planner_selection.json", sel)
