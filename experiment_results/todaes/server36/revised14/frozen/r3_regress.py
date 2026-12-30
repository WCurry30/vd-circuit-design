import json
from copy import deepcopy

from archive import deck, trials
from paired_stats import rows
from r2_common import CASES, R2, table
from r3_symbols import R3, Catalog, bindings_for, deliver, read, save, validate


def run():
    cat = Catalog()
    checks = []
    changes = []
    for q, uid, p, want in [
        ("Ground", "G1", {}, "GND"),
        ("power:GND", "G1", {}, "GND"),
        ("Power_Symbol", "VCC", {"value": "+V"}, "VCC"),
        ("Power_Symbol", "VEE", {}, "VEE"),
        ("Power Supply", "P1", {}, None),
        ("VCC", "VEE", {}, None),
        ("Power_Symbol", "VCC", {"value": "-V"}, None),
        ("Connector_Generic_2.54mm", "J1", {"pins": 2}, "Conn_01x02"),
        ("Connector", "J1", {"symbol": "Conn_02x03_Odd_Even", "pins": 6}, "Conn_02x03_Odd_Even"),
        ("Conn_01x02", "J1", {"pin_count": 3}, None),
        ("LM2904", "U1", {"pins": 2}, None),
    ]:
        c = dict(uid=uid, search_query=q, parameters=p)
        part = cat.lookup(c)
        assert (part or {}).get("lib_id") == want, c
        if part and uid != "U1":
            assert not bindings_for([c], {uid: part})[0]["spice_reference"]
        checks.append(dict(**c, expected=want))
    for f in sorted((R2 / "paired").glob("*/full/plan.json")):
        plan = read(f)
        old = read(f.parent / "retrieved.json")
        new = cat.parts(plan)
        for c in plan["components"]:
            k = c["uid"]
            changes.append(
                dict(
                    task=f.parents[1].name,
                    uid=k,
                    query=c["search_query"],
                    old=(old[k] or {}).get("lib_id"),
                    new=(new[k] or {}).get("lib_id"),
                )
            )
    index = {(x["model"], x["task"], int(x["repeat"])): x for x in rows("revised1/roundtrip.csv")}
    amps = {(x["model"], x["task"], int(x["repeat"])) for x in rows("revised1/opamps.csv")}
    records = []
    for (m, t, r, a), src, j, end in trials():
        if a != "full" or (m, t, r) not in amps or index[m, t, r]["status"] != "pass":
            continue
        dest = R3 / "regression" / m / t / str(r)
        before = json.loads(index[m, t, r]["before_xml"])
        after = deliver(
            deck(src, end),
            read(src / "retrieved.json"),
            read(src / "component_bindings.json"),
            CASES[t],
            dest,
            cat,
        )
        assert len(before) == len(after) > 0 and max(abs(x - y) for x, y in zip(before, after)) < 1e-6
        spec = read(dest / "projection.json")
        g = sum(v == "0" and k.endswith((":3", ":5")) for k, v in spec["nets"].items())
        if g and not records:
            for tag in ["missing", "short", "supply"]:
                bad = deepcopy(spec)
                pin = next(k for k, v in spec["nets"].items() if k.endswith(":3") and v == "0")
                if tag == "missing":
                    del bad["nets"][pin]
                elif tag == "short":
                    bad["nets"][pin] = bad["nets"][pin[:-1] + "2"]
                else:
                    bad["power"]["0"] = "VEE"
                try:
                    validate(bad, read(dest / "symbols.json"))
                except ValueError:
                    checks.append(dict(rejected=tag))
                else:
                    raise AssertionError(tag)
        records.append(
            dict(
                model=m,
                task=t,
                repeat=r,
                ground=g,
                pins=len(spec["nets"]),
                before=before,
                after=after,
                rails=spec["power"],
            )
        )
    assert sum(x["ground"] for x in records) == 35 and len(checks) == 14
    save(R3 / "checks.json", checks)
    table(R3 / "regression.csv", records)
    table(R3 / "lookup.csv", changes)
    print(len(records), len(checks))


if __name__ == "__main__":
    run()
