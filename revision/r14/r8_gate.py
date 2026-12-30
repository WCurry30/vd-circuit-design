from r8_run import ROOT, read, save, OUT
from r2_common import table
from r6_audit import ledger, stats
from r7_physical import voltages


def gate():
    r = ROOT / "pilot"
    assert read(r / "done.json")["completed"] == 6
    cfg = read(ROOT / "protocol.json")
    rows = []
    paid = []
    allcalls = []
    for k, items in cfg["pilot"].items():
        calls = ledger(
            r / k,
            dict(tasks=list(items), cap=sum(sum(cfg["limits"][a]) for aa in items.values() for a in aa)),
        )
        allcalls += calls
        for c in calls:
            d = r / k / c["path"]
            origin = read(d / "origin.json")
            req = read(d / "request.json")
            if origin["reused"]:
                for name in ("request.json", "response.json"):
                    assert read(d / name) == read(OUT / origin["path"] / name)
            else:
                paid.append(c)
        for t, arms in items.items():
            for a in arms:
                f = r / k / t / a
                h = read(f / "history.json")
                rec = read(f / "result.json")
                assert h and not rec["error"]
                assert not any(x["passed"] for x in h[:-1]) and (len(h) == 3 or rec["passed"])
                if a == "pure":
                    assert read(f / "bindings.json") and read(f / "plan.json")["components"]
                if a in ("feedback", "reuse"):
                    assert any(x["deck"] for x in h)
                    for i, x in enumerate(h, 1):
                        req = read(f / f"generation_{i}/request.json")
                        assert "circuit = Circuit('design')" in req["messages"][1]["content"]
                        assert "name 'circuit' is not defined" not in x["feedback"]
                elif t == "eda_010":
                    levels = voltages(read(f / "plan.json"))[0]
                    work = f / f"attempt_{len(h)}"
                    spec = read(work / "core/projection.json")
                    actual = sorted(float(q[-1]) for q in spec["fixture"] if q[1] in ("VCC", "VEE"))
                    assert not levels or actual == levels
                rows.append(
                    dict(
                        block=k,
                        task=t,
                        arm=a,
                        generations=len(h),
                        decks=sum(bool(x["deck"]) for x in h),
                        passed=rec["effective"],
                        reused=sum(read(x)["reused"] for x in f.glob("*/origin.json")),
                    )
                )
    table(r / "review.csv", rows)
    info = dict(ok=True, total=stats(allcalls), new=stats(paid), trials=len(rows))
    save(ROOT / "gate.json", info)
    print(info)


if __name__ == "__main__":
    gate()
