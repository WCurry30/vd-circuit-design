"""Audit existing deliveries. A connector projection is an offline extension, never a model selection."""

import re
from functools import lru_cache
from r7_run import R7, SRC, CASES, read, save, Catalog
from r3_symbols import draw
from revised_delivery import metrics, evaluate_text
from schematic_check import export
from r2_common import table

OUT = R7 / "physical_v2"


def port_ok(nets):
    return all(
        nets.get(k) == v for k, v in {"P1:1": "IN", "P1:2": "0", "J1:1": "OUT", "J1:2": "0"}.items()
    )


def connector(cat):
    folder = SRC / "eda_006/full"
    core = folder / "attempt_2/core"
    spec = read(core / "projection.json")
    syms = read(core / "symbols.json")
    parts = read(folder / "retrieved.json")
    plan = {x["uid"]: x for x in read(folder / "plan.json")["components"]}
    assert not parts["J1"] and "BNC" in plan["J1"]["search_query"]
    assert parts["P1"]["lib_id"] == "Conn_01x02"
    for uid, signal, sym in [("J1", "OUT", cat.exact("Conn_Coaxial")), ("P1", "IN", parts["P1"])]:
        assert uid not in syms and {p["num"] for p in sym["pins"]} == {"1", "2"}
        syms[uid] = sym
        pins = {uid + ":1": signal, uid + ":2": "0"}
        spec["nets"].update(pins)
        spec["devices"].append([uid, list(pins), sym["lib_id"]])
        spec["mappings"].append(
            dict(
                ref=uid,
                uid=uid,
                lib=sym["lib_id"],
                connections=pins,
                source="offline port assignment",
                symbol_only=True,
            )
        )
    save(OUT / "projection.json", spec)
    save(OUT / "symbols.json", syms)
    sch = OUT / "design.kicad_sch"
    draw(spec, syms, sch)
    components, nets = export(sch)
    assert (
        port_ok(nets)
        and nets == spec["nets"]
        and set(components) == set(syms) - set(spec["power"].values())
    )
    for uid in ("J1", "P1"):
        swapped = nets.copy()
        a, b = uid + ":1", uid + ":2"
        swapped[a], swapped[b] = swapped[b], swapped[a]
        assert not port_ok(swapped)
    rows = []
    for ref, pins, val in spec["devices"]:
        uid = pins[0].split(":")[0]
        lib, value = components[uid]
        assert (lib, value) == (syms[uid]["lib_id"], val)
        if uid not in ("J1", "P1"):
            rows.append([ref, *[nets[p] for p in pins], value])
    for row in spec["fixture"]:
        port = {"VIN": "P1", "RLOAD": "J1"}.get(row[0])
        if port:
            row[1:3] = [nets[port + ":1"], nets[port + ":2"]]
    wire = (
        "* From KiCad XML and test fixture\n"
        + "\n".join(" ".join(x) for x in spec["fixture"] + rows)
        + "\n.end\n"
    )
    ev = evaluate_text(wire, CASES["eda_006"], OUT / "evaluation")
    before = metrics(core / "remapped")
    after = metrics(OUT / "evaluation")
    assert ev.passed and before == after and before
    save(
        OUT / "ports.json",
        dict(
            source="R6b eda_006 Full attempt 2. Manually specified signal/return roles. P1 retrieved. Generic coaxial symbol substituted for unresolved J1. No package claim. Original plan +/-5 V disagrees with test fixture +/-15 V.",
            before=before,
            after=after,
            pins=len(nets),
            parts=len(components),
            swapped_rejected=2,
        ),
    )


def voltages(plan):
    explicit = set()
    labels = []
    for c in plan["components"]:
        q = c["search_query"]
        p = c.get("parameters") or {}
        if not re.search(r"power|vcc|vee|vdd|[+-]\d+V", q, re.I):
            continue
        fields = [q] + [str(p[k]) for k in ["net_name", "symbol", "voltage"] if p.get(k)]
        labels.append(" ".join(fields))
        for s in fields:
            for v in s.split("_or_"):
                m = re.fullmatch(r"(?:power(?:symbol)?:)?([+-]?\d+(?:\.\d+)?)V", v.strip(), re.I)
                if m:
                    explicit.add(float(m[1]))
    # The SPICE reference node is present independently of supply sources.
    explicit.discard(0.0)
    return sorted(explicit), labels


def bjt_ok(uid, pp, nets, expected):
    keys = [uid + ":" + p for p in ["3", "2", "1"]]
    return pp == keys and [nets.get(k) for k in keys] == expected


def check(cat):
    rails = []
    pins = []
    for stage, root, pattern in [("R6b", SRC, "eda_*/*/result.json")] + [
        (k, R7 / k, "*/eda_*/*/result.json") for k in ("repeat1", "repeat2")
    ]:
        for f in sorted(root.glob(pattern)):
            rec = read(f)
            arm = rec["arm"]
            t = rec["task"]
            if arm not in ["full", "pure"] or not rec["effective"]:
                continue
            folder = f.parent
            core = folder / f"attempt_{rec['generations']}" / "core"
            s = read(core / "projection.json")
            symbols = read(core / "symbols.json")
            explicit, labels = voltages(read(folder / "plan.json"))
            fixture = {}
            conditions = []
            for item in s["fixture"]:
                if item[0].startswith("V") and item[1] in ("VCC", "VEE", "VDD") and item[2] == "0":
                    fixture[item[0]] = float(item[-1])
            for ch in CASES[t]["checks"]:
                dc = ch.get("condition", {}).get("dc_sources", {})
                conditions.append({k: dc.get(k, v) for k, v in fixture.items()})
            levels = sorted({float(v) for x in conditions for v in x.values()})
            assert levels
            status = (
                "no_fixed_literal"
                if not explicit
                else "conflict"
                if set(explicit) - set(levels)
                else "covered"
            )
            rails.append(
                dict(
                    stage=stage,
                    t=t,
                    arm=arm,
                    labels=" | ".join(labels),
                    explicit=explicit,
                    fixture=fixture,
                    conditions=conditions,
                    levels=levels,
                    source=s["rail_sources"],
                    screen=status,
                )
            )
            for ref, pp, value in s["devices"]:
                if not ref.upper().startswith("Q"):
                    continue
                uid = pp[0].split(":")[0]
                assert symbols[uid]["lib_id"] == "Q_NPN_EBC" and value == "2N2222"
                _, nets = export_copy(core, stage, t, arm)
                line = next(
                    x.split()
                    for x in read(core.parent / "normalization.json")["normalized"].upper().splitlines()
                    if x.split() and x.split()[0] == ref.upper()
                )
                expected = line[1:4]
                assert bjt_ok(uid, pp, nets, expected) and not bjt_ok(uid, pp[::-1], nets, expected)
                pins.append(
                    dict(
                        stage=stage,
                        t=t,
                        arm=arm,
                        uid=uid,
                        CBE=pp,
                        nets=expected,
                        symbol="Q_NPN_EBC",
                        reversed_rejected=True,
                        exact_part=bool(cat.exact(value)),
                    )
                )
    table(OUT / "rails.csv", rails)
    table(OUT / "bjt.csv", pins)
    print(len(rails), [x["t"] for x in rails if x["screen"] == "conflict"], len(pins))


@lru_cache(None)
def export_copy(core, stage, t, arm):
    sch = OUT / f"{stage}_{t}_{arm}.kicad_sch"
    if not sch.exists():
        sch.write_bytes((core / "design.kicad_sch").read_bytes())
    return export(sch)


if __name__ == "__main__":
    OUT.mkdir()
    cat = Catalog()
    connector(cat)
    check(cat)
