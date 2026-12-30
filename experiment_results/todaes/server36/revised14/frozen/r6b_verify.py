from r6_run import Catalog, OUT, read, R6, protocol
from r3_paired import Picker
from r2_common import table


def run():
    cat = Catalog()
    p = protocol("medium")
    src = OUT / "revised6/medium"
    old = read(src / "protocol.json")
    assert all(old[k] == p[k] for k in p if k != "scope")
    log = []
    for q, params, expect in [
        ("2N2222 NPN transistor", {}, "Q_NPN_EBC"),
        ("2N2222", {}, "Q_NPN_EBC"),
        ("2N2222 NPN transistor", {"symbol": "Q_NPN_BCE"}, "Q_NPN_BCE"),
        ("2N2222", {"symbol": "Q_NPN_BEE"}, None),
        ("2N2222", {"symbol": "Q_PNP_EBC"}, None),
        ("2N2222A", {}, None),
        ("2N2222", {"pin_count": 2}, None),
    ]:
        hit = cat.lookup(dict(search_query=q, parameters=params))
        assert (hit or {}).get("lib_id") == expect, (q, hit and hit["lib_id"])
        assert not hit or hit["role_only"]
    picker = Picker("dual supply", cat)
    picker.search(
        [
            dict(query="power_supply", parameters=dict(voltage=12)),
            dict(query="power_supply", parameters=dict(voltage=-12)),
        ]
    )
    try:
        picker.bind([dict(uid="VEE", option="Q1", lib_id="+12V")])
    except ValueError as e:
        assert "VEE" in str(e) and "+12V" in str(e)
    else:
        raise AssertionError("rail sign mismatch accepted")
    picker.bind([dict(uid="VEE", option="Q2", lib_id="-12V")])
    for t in p["tasks"]:
        for a in ["full", "pure"]:
            folder = src / t / a
            if (folder / "plan.json").exists():
                data = read(folder / "retrieved.json")
                for item in read(folder / "plan.json")["components"]:
                    lib = (cat.lookup(item) or {}).get("lib_id")
                    assert lib == (data[item["uid"]] or {}).get("lib_id")
                    log.append(dict(t=t, a=a, uid=item["uid"], lib=lib))
    table(R6 / "matched.csv", log)
    print("PASS", len(log))


if __name__ == "__main__":
    run()
