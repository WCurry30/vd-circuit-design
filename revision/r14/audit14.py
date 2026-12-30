from check14 import ROOT, duplicate
from run14 import setup
from r8_run import read, save
from facts12 import expected
from r9_summary import write
import r9_audit
import json, re

p = setup()
assert read(ROOT / "held/done.json")["tasks"] == 10
r9_audit.ROOT = ROOT
r9_audit.config = lambda job, k: p
r9_audit.verify("1", "held_audit")
rows = []
dups = []
for t in p["tasks"]:
    for a in p["orders"][t]:
        d = ROOT / "held" / "1" / t / a
        tid = str(d.relative_to(ROOT))
        h = read(d / "history.json")
        ac = a in ("feedback", "reuse")
        if ac:
            assert not any((d / x).exists() for x in ["bindings.json", "retrieved.json", "plan.json"])
        for f in d.glob("*/request.json"):
            s = json.dumps(read(f)["messages"])
            assert not re.search("eda_[0-9]{3}|Offline qualification|reference_sha256|blind1[34]_", s)
        for n, x in enumerate(h, 1):
            work = d / f"generation_{n}"
            msgs = read(work / "request.json")["messages"]
            if ac:
                assert len(msgs) == 2 * n and not any(
                    (work / v).exists()
                    for v in ["action.json", "diagnostics.json", "advice.json", "rc_advice.json"]
                )
                if n > 1:
                    assert msgs[-1]["content"] == expected(d, n)
            if x["deck"]:
                dup = duplicate(
                    tid,
                    n,
                    x["passed"],
                    x["deck"],
                    read(work / "response.json")["choices"][0]["message"]["content"],
                )
                if dup:
                    dups.append(dup)
        rows.append(
            dict(
                trial_id=tid,
                generations=len(h),
                ac_replies_checked=max(0, len(h) - 1) if ac else 0,
                passed=int(any(x["passed"] for x in h)),
            )
        )
write(ROOT / "held_audit/scope.csv", rows)
save(ROOT / "held_audit/duplicates.json", dups)
