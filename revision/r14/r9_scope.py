from r9_catalog import Catalog, role
from r8_run import OUT, save, read, ROOT
from r2_common import table
from r8_summary import load
import json

old = OUT / "revised8"


def setup():
    assert ROOT.name == "revised9"
    cat = Catalog()
    test = []
    for q, p, want in [
        ("supply", {"symbol": "VCC"}, "VCC"),
        ("supply", {"symbol": "VEE", "voltage": 12}, None),
        ("supply", {"symbol": "power:-15V"}, "-15V"),
        ("supply", {"voltage": 12, "type": "dual"}, None),
        ("supply", {"net": "GND", "symbol": "VEE"}, None),
        ("supply", {}, None),
        ("power connector", {"pin_count": 2}, "Conn_01x02"),
        ("LED connector", {}, None),
        ("LED connector", {"pin_count": 2, "pins": 3}, None),
        ("BNC Connector", {"pin_count": 3}, None),
        ("BNC Connector", {"pin_count": 2}, "Conn_Coaxial"),
        ("2N2222", {"symbol": "Q_NPN_2N2222"}, None),
        ("electret microphone", {"symbol": "Electret_Microphone"}, None),
    ]:
        v = cat.lookup(dict(search_query=q, parameters=p)) or {}
        assert v.get("lib_id") == want, (q, p, v.get("lib_id"))
        test.append(dict(q=q, p=p, got=want))
    rows = []
    changes = {}
    cfg = read(old / "protocol.json")
    for x in load(old / "binding_review/queries.csv"):
        k, t, a = x["k"], x["t"], x["arm"]
        c = dict(search_query=x["query"], parameters=json.loads(x["parameters"]))
        if a == "full":
            comps = read(old / "main" / k / t / a / "plan.json")["components"]
            [c] = [z for z in comps if z["uid"] == x["option"]]
        v = cat.lookup(c) or {}
        lib = v.get("lib_id", "")
        rows.append(dict(**x, new=lib, kind=role(c), generic=v.get("role_only", False)))
        if lib != x["lib"]:
            assert not x["lib"] and lib, (k, t, a, x["query"], x["lib"], lib)
            changes.setdefault((k, t), set()).update(["full", "equal_call"] if a == "full" else ["pure"])
            print("changed", k, t, a, x["option"], x["query"], lib)
    table(ROOT / "scope.csv", rows)
    save(ROOT / "regression.json", test)
    assert len(rows) == 859
    slots = [dict(k=k, t=t, arms=sorted(v)) for (k, t), v in sorted(changes.items())]
    policy = dict(
        model=cfg["model"],
        slots=slots,
        source="revised8/main",
        max_new=sum(6 if "full" in s["arms"] else 0 for s in slots)
        + sum(6 for s in slots if "pure" in s["arms"]),
        rule="All changed catalog results, paired control shares new full planning. Only new or changed requests. Retain every other arm. No model retries. Same seed, budget, evaluator, raw stop. Complete means all declared lookups, including fixtures. Generic symbols separately counted. No post-hoc substitutions.",
    )
    assert policy["max_new"] <= 60 and policy["max_new"] > 0
    print(policy)
    save(ROOT / "scope.json", policy)
    save(ROOT / "protocol.json", cfg)
    save(ROOT / "pricing.json", read(old / "pricing.json"))


if __name__ == "__main__":
    setup()
