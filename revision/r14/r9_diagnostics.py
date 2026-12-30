"""Post-hoc accounting, based on terminal evaluation and separate per-step tags."""

import sys, json, re
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET
from r9_summary import load, write, read


def check_xml(d):
    spec = read(d / "projection.json")
    symbols = read(d / "symbols.json")
    tree = ET.parse(d / "design.xml")
    pins = {}
    for net in tree.findall("./nets/net"):
        label = net.get("name").lstrip("/")
        for node in net.findall("node"):
            key = node.get("ref") + ":" + node.get("pin")
            assert key not in pins
            pins[key] = "0" if label == "GND" else label
    assert pins == spec["nets"]
    parts = {
        x.get("ref"): (x.find("libsource").get("part"), x.findtext("value"))
        for x in tree.findall("./components/comp")
    }
    assert set(parts) == set(symbols) - set(spec["power"].values())
    deck = list(spec["fixture"])
    for name, keys, value in spec["devices"]:
        uid = keys[0].split(":")[0]
        assert parts[uid] == (symbols[uid]["lib_id"], value)
        deck.append([name, *[pins[k] for k in keys], value])
    assert (d / "remapped/input.cir").read_text().splitlines()[1:-1] == [" ".join(x) for x in deck]
    assert read(d / "remapped/joint_evaluation.json")["passed"]
    return len(pins), len(parts), sum(x == ["fixture"] for x in spec["rail_sources"].values())


def flags(d, h):
    ev = d / "evaluation/joint_evaluation.json"
    bad = []
    detail = h.get("feedback", "")
    devices = []
    if ev.is_file():
        bad = [k for k, v in read(ev)["structure"].items() if not v]
    if (d / "score.json").exists():
        detail = read(d / "score.json").get("detail") or ""
    if (d / "normalization.json").exists():
        for line in read(d / "normalization.json")["normalized"].upper().splitlines():
            f = line.split()
            if not f or f[0][0] not in "XQMD":
                continue
            pos, models = {
                "X": (6, ["LM2904"]),
                "Q": (4, ["2N2222"]),
                "M": (5, ["EDA_NMOS"]),
                "D": (3, ["1N4733A", "LED"]),
            }[f[0][0]]
            if len(f) <= pos or f[pos] not in models:
                devices.append(line)
    iface = any(x.startswith("condition_") for x in bad) or bool(
        re.search(r"required testbench element|no such vector OUT|i\(VLOAD\) is not", detail, re.I)
    )
    return dict(
        contract=int(bool(devices)),
        interface=int(iface),
        structure=int(any(not x.startswith("condition_") for x in bad)),
        checks=json.dumps(bad),
        device_rows=json.dumps(devices),
        detail=detail[:240],
    )


def run(base, out):
    out.mkdir()
    un = base / "unified"
    trials = load(un / "trials.csv")
    ds = {r["trial_id"]: r for r in load(un / "delivery.csv")}
    prior = load(base / "previous/delivery.csv")
    oldparts = load(base / "previous/components.csv")
    gaps = []
    items = []
    terminal = []
    maps = []
    groups = []
    rem = []
    gate_rows = []
    for x in prior:
        if x["arm"] != "full" or x["effective"] != "1" or x["complete"] == "1":
            continue
        tid = x["trial_id"]
        missing = [p for p in oldparts if p["trial_id"] == tid and not p["lib"]]
        qs = sorted({p["q"] for p in missing})
        assert len(qs) == 1
        kind = {
            "2N2222": "specific_symbol_absent",
            "Connector_Coaxial:BNC": "interface",
            "BNC Connector": "interface",
            "Power_Symbol": "interface",
            "Net Label": "non_part",
            "NetLabel": "non_part",
            "DC Power Source": "non_part",
            "DC Power Supply": "non_part",
        }[qs[0]]
        gaps.append(
            dict(
                trial_id=tid,
                uid=x["missing"],
                query=qs[0],
                group=kind,
                old_core=x["core"],
                new_complete=ds[tid]["complete"],
                new_effective=ds[tid]["effective"],
                new_core=ds[tid]["core"],
            )
        )
    assert len(gaps) == 9
    for r in trials:
        tid = r["trial_id"]
        d = base / tid
        h = read(d / "history.json")
        ident = dict(scope=r["scope"], arm=r["arm"], trial_id=tid)
        row = dict(
            contract=0, interface=0, structure=0, checks="[]", device_rows="[]", detail=r["error"]
        )
        for i, x in enumerate(h, 1):
            w = d / f"attempt_{i}"
            row = flags(w, x)
            items.append(dict(**ident, n=i, passed=int(x["passed"]), **row))
        if r["effective"] == "1":
            label = "pass"
        elif not h:
            label = "selection"
        elif not h[-1]["deck"]:
            label = "execution"
        elif row["contract"]:
            label = "contract"
        elif row["interface"]:
            label = "interface"
        elif row["structure"]:
            label = "structure"
        elif r["failure"] in ("simulation", "parse"):
            label = "syntax_sim"
        else:
            label = "electrical"
        terminal.append(dict(**ident, result=label, **row))
        if tid not in ds:
            continue
        x = ds[tid]
        gate = read(w / "binding_gate.json") if h and h[-1]["deck"] else {}
        islive = x["effective"] == "1"
        issues = " ".join(gate.get("issues", []))
        source = Counter(v["source"] for v in gate.get("mapping", []))
        pins = parts = fixture = 0
        diff = ""
        lib = int(x["complete"])
        strict = int(x["strict"])
        core = int(x["core"])
        if core:
            pins, parts, fixture = check_xml(w / "core")
            ag = (
                base
                / ("audit_ok" if r["scope"] == "main" else "held_audit")
                / str(r["repeat"])
                / "simulation"
                / r["task"]
                / r["arm"]
                / w.name
                / "core"
            )
            assert check_xml(ag) == (pins, parts, fixture)
            diff = max(abs(b - a) for b, a in zip(gate["before"], gate["after"]))
            assert diff < 1e-6
        maps.append(
            dict(
                **ident,
                effective=int(islive),
                complete=lib,
                core=core,
                strict=strict,
                complete_strict=lib * strict,
                without_inferred=int(
                    bool(strict * lib and not source["unique_unused"] and not source["generic_copy"])
                ),
                without_generic_or_inferred=int(
                    bool(
                        int(x["no_generic"])
                        and not source["unique_unused"]
                        and not source["generic_copy"]
                    )
                ),
                pins=pins,
                devices=parts,
                fixture_rails=fixture,
                generic_copy=source["generic_copy"],
                inferred=source["unique_unused"],
                delta=diff,
                issues=issues,
                mos=int(bool(re.search(r"\bM\S*:unsupported_model_or_ports", issues))),
                unbound=int("unresolved_binding" in issues),
                transistor=int("unverified_transistor" in issues),
                model_mismatch=int("model_mismatch" in issues),
                binding=gate.get("binding", ""),
            )
        )
    for scope in ("main", "held"):
        for a in ("full", "pure", "feedback", "reuse", "equal_call"):

            def select(rows):
                return [r for r in rows if r["scope"] == scope and r["arm"] == a]

            z = select(terminal)
            c = Counter(x["result"] for x in z)
            sub = select(trials)
            hit = Counter(r["recovery"] for r in sub if r["recovery"])
            groups.append(
                dict(
                    scope=scope,
                    arm=a,
                    n=len(z),
                    failed=len(z) - c["pass"],
                    **{
                        k: c[k]
                        for k in [
                            "selection",
                            "execution",
                            "contract",
                            "interface",
                            "structure",
                            "syntax_sim",
                            "electrical",
                        ]
                    },
                    ever_interface=sum(
                        any(y["interface"] for y in select(items) if y["trial_id"] == r["trial_id"])
                        for r in z
                    ),
                    ever_contract=sum(
                        any(y["contract"] for y in select(items) if y["trial_id"] == r["trial_id"])
                        for r in z
                    ),
                )
            )
            rem.append(
                dict(
                    scope=scope,
                    arm=a,
                    first=sum(int(x["first"]) for x in sub),
                    later=sum(hit.values()),
                    interface=hit["interface"],
                    electrical=hit["electrical_or_model"],
                    wiring_mixed=hit["wiring_or_mixed"],
                    other=hit["generation"] + hit["parse"] + hit["format"],
                    effective=c["pass"],
                    filtered=sum(int(x["filtered"]) for x in sub),
                )
            )
            if a in ("full", "pure"):
                g = [x for x in select(maps) if x["effective"]]
                gate_rows.append(
                    dict(
                        scope=scope,
                        arm=a,
                        n=len(z),
                        **{
                            k: sum(v[k] for v in g)
                            for k in [
                                "effective",
                                "complete",
                                "core",
                                "strict",
                                "complete_strict",
                                "without_inferred",
                                "without_generic_or_inferred",
                                "pins",
                                "mos",
                                "unbound",
                                "transistor",
                                "model_mismatch",
                            ]
                        },
                        symbol_only=sum(v["binding"] == "symbol_only" and v["core"] for v in g),
                    )
                )
    for key, data in [
        ("failures", groups),
        ("terminal", terminal),
        ("attempt_tags", items),
        ("repairs", rem),
        ("gaps", gaps),
        ("mapping", maps),
        ("delivery", gate_rows),
    ]:
        write(out / (key + ".csv"), data)
    print(
        "trials",
        len(terminal),
        "attempts",
        len(items),
        "checked XML pairs",
        sum(x["core"] for x in maps),
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
