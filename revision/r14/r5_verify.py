from r2_common import CASES, read, save, score2, table
from r3_symbols import bindings_for
from r3_paired import Picker
from r4_loop import R4
from r5_rules import Catalog, dc_feedback, assess, R5, CLARIFY
from revised_delivery import project
from copy import deepcopy
import sys


def run():
    dst = R5 / sys.argv[1]
    dst.mkdir()
    cat = Catalog()
    rows = []
    for q, params, expected in [
        ("pin header", {}, None),
        ("Connector", {}, None),
        ("pin header", dict(pin_count=2), "Conn_01x02"),
        ("Conn_01x02", dict(pins=3), None),
        ("Connector", dict(symbol="Conn_01x02"), "Conn_01x02"),
        ("Power_Symbol_GND", dict(symbol="power:GND", net_name="GND"), "GND"),
        ("Power_Symbol_GND", dict(net_name="VEE"), None),
        ("power:+VCC", {}, "VCC"),
        ("power:-VEE", {}, "VEE"),
        ("power:-VCC", {}, None),
        ("2N2222", {}, "Q_NPN_EBC"),
        ("2N2222A", {}, None),
    ]:
        c = dict(search_query=q, parameters=params, uid="PART1")
        got = cat.lookup(c)
        assert (got or {}).get("lib_id") == expected, (q, expected, (got or {}).get("lib_id"))
        if q == "2N2222":
            assert bindings_for([c], {"PART1": got})[0]["spice_prefix"] == "Q"
        rows.append(dict(query=q, params=params, expected=expected, observed=(got or {}).get("lib_id")))
    table(dst / "lookup.csv", rows)
    pick = Picker("Output connector", cat)
    pick.search(["pin header"])
    assert CLARIFY in pick.messages[-1]["content"]
    pick.search([{"query": "pin header", "parameters": {"pin_count": 2}}])
    pick.bind([dict(uid="J1", option="Q2", lib_id="Conn_01x02")])
    src = R4 / "paired/eda_007/feedback"
    deck = read(src / "history.json")[0]["deck"]
    assert (
        dc_feedback(deck)
        and not dc_feedback(deck + "R1x OUT 0 100k\n")
        and not dc_feedback(deck + "R1x OUT A 100k\nR2x A 0 100k\n")
    )
    ev = score2(deck, CASES["eda_007"], dst / "dc")
    assert "OUT lacks" in ev["detail"] and not ev["passed"]
    log = []
    for folder in sorted((R4 / "paired").glob("*/*")):
        if folder.name not in ("full", "pure"):
            continue
        t = folder.parent.name
        work = folder / f"attempt_{len(read(folder / 'history.json'))}"
        z = assess(folder, work, CASES[t], cat, dst / t / folder.name)
        log.append(dict(task=t, arm=folder.name, **z))
        print(t, folder.name, z["core"], z["delivery"], z["issues"])
        if t == "eda_005" and folder.name == "pure":
            assert any("model_mismatch" in x for x in z["issues"])
            continue
        assert z["core"] and z["delivery"] == (t != "eda_007")
        if t == "eda_007":
            data = read(folder / "retrieved.json")
            links = read(folder / "bindings.json")
            uid = next(x["physical_uid"] for x in links if x["spice_prefix"] == "Q")
            text = read(work / "normalization.json")["normalized"]
            for order in ["BCE", "EBC", "CBE"]:
                data[uid] = deepcopy(cat.exact("Q_NPN_" + order))
                spec, _ = project(text, data, links)
                assert not spec["issues"]
                pins = next(row[1] for row in spec["devices"] if row[0].startswith("Q"))
                assert [order[int(p.split(":")[-1]) - 1] for p in pins] == list("CBE")
            data[uid]["lib_id"] = "Q_NPN_EBC"
            assert project(text, data, links)[0]["issues"]
    save(dst / "replay.json", log)
    print("PASS", len(log))


if __name__ == "__main__":
    run()
