"""Fresh requirements within existing topologies. Only the public tests reach generation."""

from copy import deepcopy
import json, sys, random
from r8_run import ROOT, OUT, read, save, CASES, LIMITS
from archive import ROOT as PROJECT
from r2_common import score2, table
from revised_delivery import metrics


def specs():
    def dual(v, r):
        return dict(dc_sources=dict(VCC=v, VEE=-v), resistances={"RLOAD": r})

    def dc(v, r):
        return dict(dc_sources=dict(VDD=v), resistances={"RLOAD": r})

    yield (
        "005",
        "Design an inverting op-amp amplifier with grounded positive input and a resistive feedback pair. Deliver gain -2.4 at 1 kHz into both 6.8 kohm and 15 kohm loads with dual 8 V supplies.",
        [(0, -2.4, dual(8, r)) for r in (6800, 15000)],
        dict(VCC="8", VEE="-8", RLOAD="6.8k", RF="24k"),
        ("RF", "68k"),
    )
    yield (
        "010",
        "Build an active first-order low-pass filter with an RC input section and an op-amp voltage follower. The cutoff must be 1.6 kHz for both 12 kohm and 33 kohm output loads on dual 7 V supplies.",
        [(0, 1600, dual(7, r)) for r in (12000, 33000)],
        dict(VCC="7", VEE="-7", RLOAD="12k", R1="9.95k"),
        ("C1", "100n"),
    )
    yield (
        "027",
        "Design an inverting active low-pass filter with one op-amp, an input resistor and a parallel feedback resistor and capacitor. Set the cutoff at 620 Hz under a 15 kohm load, use dual 8 V supplies and decouple each rail.",
        [(0, 620, dual(8, 15000))],
        dict(VCC="8", VEE="-8", RLOAD="15k", RF="25.67k", RIN="25.67k"),
        ("CF", "1n"),
    )
    yield (
        "202",
        "Build a four-resistor op-amp difference amplifier on dual 9 V supplies driving 15 kohm. At 1 kHz target differential gain +2.7. Limit output magnitude to 10 mV when both inputs receive the same 1 V AC signal.",
        [
            (i, v, dict(dual(9, 15000), ac_sources={"VIP": [a, 0], "VIN": [a, phase]}))
            for i, v, a, phase in [(0, 2.7, 0.5, 180), (1, 0, 1, 0)]
        ],
        dict(VCC="9", VEE="-9", R2="27k", R4="27k", RLOAD="15k"),
        ("R4", "100k"),
    )
    yield (
        "203",
        "Build a common-emitter amplifier with a single NPN transistor, divider bias, an unbypassed emitter resistor and AC coupling at both ports. Achieve gain -4 at 1 kHz for 6.8 kohm and 10 kohm loads on a 12 V supply.",
        [(0, -4, dc(12, r)) for r in (6800, 10000)],
        dict(RE="560", RLOAD="6.8k"),
        ("RE", "2k"),
    )
    yield (
        "206",
        "Create a unity-gain Butterworth Sallen-Key low-pass filter for a cutoff of 1250 Hz and a 47 kohm load with dual 9 V supplies. Maintain unity gain within 5% at 25 Hz and within 6% at 300 Hz.",
        [
            (0, 1250, dual(9, 47000)),
            (1, 1, dict(dual(9, 47000), frequency_hz=25)),
            (2, 1, dict(dual(9, 47000), frequency_hz=300)),
        ],
        dict(VCC="9", VEE="-9", R1="9k", R2="9k", RLOAD="47k"),
        ("C1", "200n"),
    )
    yield (
        "208",
        "Create a 4.4 V regulator with a 5.1 V Zener reference and an NPN emitter follower. Meet the voltage specification at every combination of 10 V and 14 V input and 680 ohm and 2.2 kohm output loads.",
        [(0, 4.4, dc(v, r)) for v in (10, 14) for r in (680, 2200)],
        dict(VDD="10", RS="680", RLOAD="680"),
        ("RS", "220k"),
    )
    yield (
        "210",
        "Design a two-NPN constant-current LED sink operating at 8 mA on both 8 V and 13 V supplies. Use a pass transistor, a sense transistor, a sense resistor and a base feed resistor.",
        [(0, 0.008, dict(dc_sources={"VDD": v})) for v in (8, 13)],
        dict(VDD="8", RSENSE="82"),
        ("RSENSE", "330"),
    )


def build(name):
    dest = ROOT / name
    dest.mkdir()
    assert ROOT.name == "revised9" and all(
        (PROJECT / "revision/r9" / f.name).read_bytes() == f.read_bytes()
        for f in (ROOT / "frozen").glob("*.py")
    )
    seen = [*CASES.values(), *read(OUT / "revised5/new_cases.json").values()]
    items = {}
    checks = []
    for index, (parent, req, targets, values, (bad, wrong)) in enumerate(specs(), 1):
        ref = "eda_" + parent
        t = f"hold9_{index:02}"
        case = deepcopy(CASES[ref])
        case.pop("reference_sha256", None)
        tests = []
        for j, value, cond in targets:
            check = deepcopy(case["checks"][j])
            check["condition"] = cond
            check["target"]["value"] = value
            tests.append(check)
        assert all(
            req != v["user_requirement"] and tests != v["checks"] for v in seen + list(items.values())
        )
        case.update(
            checks=tests,
            targets=deepcopy(tests[0]["target"]),
            id=t,
            user_requirement=req,
            exposure="new requirement after R9 freeze, existing topology",
            parent_benchmark_id=ref,
            interface=case["interface"].split("Acceptance tests:")[0]
            + "Acceptance tests:\n"
            + json.dumps(tests, indent=2),
        )
        items[t] = case
        devices = {
            line.split()[0]: line.split()
            for line in (PROJECT / "revision/benchmark/references" / (ref + ".cir"))
            .read_text()
            .splitlines()
            if line and line[0] not in ".*"
        }
        for k, v in values.items():
            devices[k][-1] = v
        for typ in ("positive", "negative"):
            if typ == "negative":
                devices[bad][-1] = wrong
            text = (
                "* Offline qualification\n"
                + "\n".join(" ".join(x) for x in devices.values())
                + "\n.end\n"
            )
            d = dest / t / typ
            ev = score2(text, case, d)
            row = dict(
                task=t,
                parent=ref,
                control=typ,
                conditions=len(tests),
                passed=ev["passed"],
                results=metrics(d / "evaluation"),
                detail=ev.get("detail", ""),
            )
            checks.append(row)
            print(t, ref, typ, ev["passed"], row["results"], str(row["detail"])[:100])
    table(dest / "controls.csv", checks)
    assert all(c["passed"] == (c["control"] == "positive") for c in checks)
    save(dest / "requirements.json", items)
    rng = random.Random(71921)
    orders = {}
    for t in items:
        order = list(LIMITS)
        rng.shuffle(order)
        orders[t] = order
    policy = dict(
        orders=orders,
        tasks=list(items),
        seeds={t: 29130001 + i * 10 for i, t in enumerate(items)},
        control_offset={t: 5 for t in items},
        origins={t: [] for t in items},
        cap=len(items) * sum(sum(x) for x in LIMITS.values()),
        limits=LIMITS,
        model=read(ROOT / "protocol.json")["model"],
        design="One first pass per new within-family requirement per arm. Main protocol incl. 3 generation cap and separate planning costs; no reruns based on performance. Compare at task level. No prompt, rule or example added. Eight new specs, public conditions, eight positive and eight deliberately wrong qualification circuits derived from reference files. No new family, no estimate of human time.",
    )
    save(dest / "held_protocol.json", policy)


if __name__ == "__main__":
    build(sys.argv[1])
