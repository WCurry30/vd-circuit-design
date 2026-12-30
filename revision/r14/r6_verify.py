"""Regression checks on R5 medium only. Never include probes in model results."""

import sys
from r6_run import CASES, read, R6, Catalog, protocol, OUT, support
from r6_feedback import diagnose, validate_ce, rc_chain, rc_plan
from r2_common import score2, table
from r4_loop import proposal


def run(name):
    dest = R6 / name
    dest.mkdir()
    src = OUT / "revised5/continued/medium"
    p = protocol("medium")
    old = read(src / "protocol.json")
    assert all(v == old[k] for k, v in p.items() if k != "scope")
    cat = Catalog()
    tests = []
    for q, params, expected in [
        ("power_-VCC", {}, None),
        ("Power Symbol", {"symbol": "power_-VCC"}, None),
        ("Power_Symbol:-12V", {}, "-12V"),
        ("Power_Symbol:+12V", {"voltage": "-12 V"}, None),
        ("Power_Symbol:GND", {}, "GND"),
        ("Power_Symbol", {"net_name": "V-"}, "VEE"),
        ("DC Voltage Source", {}, None),
        ("AC Voltage Source", {}, None),
        ("Connector_02x01_Pin", {"pin_count": 2}, None),
        ("pin header", {}, None),
        ("Conn_01x02", {"pin_count": 3}, None),
        ("Connector", {"symbol": "Conn_01x02"}, "Conn_01x02"),
        ("Connector", {"symbol": "Conn_02x01_Odd_Even"}, None),
        ("power:-VEE", {}, "VEE"),
        ("2N2222", {}, "Q_NPN_EBC"),
    ]:
        part = cat.lookup(dict(search_query=q, parameters=params))
        got = (part or {}).get("lib_id")
        print(q, got)
        assert got == expected, (q, got, expected)
        tests.append(dict(q=q, params=params, expected=expected, got=got))
    table(dest / "catalog.csv", tests)
    rows = []
    changes = []
    trigger = {}
    for t in p["tasks"]:
        for a in p["arms"]:
            folder = src / t / a
            case = CASES[t]
            if a in ("full", "pure") and (folder / "plan.json").exists():
                old = read(folder / "retrieved.json")
                for c in read(folder / "plan.json")["components"]:
                    u = c["uid"]
                    before = (old[u] or {}).get("lib_id")
                    after = (cat.lookup(c) or {}).get("lib_id")
                    if before != after:
                        changes.append(
                            dict(t=t, a=a, uid=u, q=c["search_query"], before=before, after=after)
                        )
            for f in sorted(folder.glob("attempt_*/normalization.json")):
                info = read(f)
                text = info["normalized"]
                prior = read(f.parent / "score.json")
                work = dest / t / a / f.parent.name
                ev = score2(info["raw"], case, work)
                assert ev["passed"] == prior["passed"] and ev.get("measured") == prior.get("measured")
                notes = diagnose(text, case, folder)
                codes = list(notes)
                if not ev["passed"]:
                    if rc_plan(case, work):
                        codes.append("rc")
                    if case["topology"] == "degenerated_ce":
                        support(case, work, ev)
                        if (work / "sizing.json").exists() and proposal(work / "sizing.json"):
                            codes.append("ce")
                if a == "full":
                    trigger.setdefault(t, []).extend(codes)
                rows.append(dict(t=t, a=a, n=f.parent.name, passed=ev["passed"], codes=" ".join(codes)))
    print(trigger, len(rows), len(changes), [x for x in rows if x["passed"] and x["codes"]])
    table(dest / "history.csv", rows)
    table(dest / "lookup.csv", changes)
    for t, code in [
        (6, "bias_"),
        (24, "divider_"),
        (202, "parallel"),
        (203, "ce"),
        (205, "rc"),
        (210, "ammeter"),
    ]:
        assert any(x.startswith(code) for x in trigger[f"eda_{t:03}"])

    assert trigger["eda_203"].count("ce") == 1
    assert not any(x["passed"] and x["codes"] for x in rows)
    prev = OUT / "revised4/paired/eda_005/pure"
    text = read(prev / f"attempt_{len(read(prev / 'history.json'))}/normalization.json")["normalized"]
    assert "model_mismatch" in diagnose(text, CASES["eda_005"], prev)["binding"]

    def deck(t):
        return read(src / f"eda_{t:03}/full/attempt_3/normalization.json")["normalized"]

    def reject(fn, text):
        try:
            fn(text)
        except ValueError:
            return
        raise AssertionError("invalid input accepted")

    reject(rc_chain, deck(205) + "\nRextra N1 0 1k\n")
    reject(rc_chain, deck(205).replace("96.5n", "10n", 1))
    reject(rc_chain, deck(205).replace("N1 OUT1", "N1 X"))
    for bad in [deck(203).replace("4.7k", "1k"), deck(203).replace("DC 12", "DC 6")]:
        reject(lambda v: validate_ce(CASES["eda_203"], v), bad)
    for t, correct in [
        (6, deck(6).replace("C1 IN", "Rbias N002 0 1Meg\nC1 IN")),
        (24, deck(24).replace("R1 VCC", "Cref N002 0 10u\nR1 VCC")),
        (210, deck(210).replace("OUT 0 0", "K OUT 0").replace("VCC OUT LED", "VCC K LED")),
    ]:
        assert not diagnose(correct, CASES[f"eda_{t:03}"], dest)
    assert "polarity" in diagnose(deck(6).replace("VCC VEE OUT", "VEE VCC OUT"), CASES["eda_006"], dest)
    print("PASS")


if __name__ == "__main__":
    run(sys.argv[1])
