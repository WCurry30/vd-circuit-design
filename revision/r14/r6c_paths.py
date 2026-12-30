"""Advisory topology checks on public, named ports. Never change the gate or transfer function."""

import math
from r2_common import _spice_number


def path_notes(rows, case):
    notes = {}
    edges = {}
    caps = {}
    driven = set()
    amps = []
    for d in rows:
        if len(d) < 4:
            continue
        edge = frozenset(d[1:3])
        kind = d[0][0]
        if kind == "R":
            edges.setdefault(edge, []).append(d)
        if kind == "C":
            caps[edge] = d[0]
        if kind == "V" and "0" in edge:
            driven.update(edge - {"0"})
        if kind == "X" and len(d) == 7 and d[-1] == "LM2904":
            amps.append(d)
    for ref, ip, im, hi, lo, out, _ in amps:
        if ip == im:
            notes["short_" + ref] = (
                f"{ref} inputs share {ip}. Check the input and feedback nets separately. A voltage follower returns its output to the negative input."
            )
        if (
            case["topology"] == "single_supply_audio"
            and out != "OUT"
            and frozenset((out, "OUT")) in caps
            and frozenset((im, "OUT")) in edges
            and frozenset((im, out)) not in edges
        ):
            notes["dc_feedback_" + ref] = (
                f"{ref} senses OUT after the output coupling capacitor. At DC the capacitor is open. Check negative feedback from the actual amplifier output {out} to {im}, before coupling."
            )
        if case["topology"] != "difference_amplifier" or len(amps) != 1:
            continue
        nodes = case["checks"][0]["nodes"]
        plus = nodes["input"].upper()
        minus = nodes["input_negative"].upper()
        if {ip, im} & driven:
            notes["clamped"] = (
                "Ideal sources directly fix amplifier input voltage. Distinguish source nodes from resistor junctions. Check the negative feedback and ground reference arms and match both resistor ratios for common-mode rejection."
            )
            continue
        if len({plus, minus, ip, im, out, "0"}) != 6:
            continue
        arms = [
            edges.get(frozenset(term), []) for term in [(minus, im), (im, out), (plus, ip), (ip, "0")]
        ]
        if any(len(a) != 1 for a in arms):
            continue
        try:
            vals = [_spice_number(a[0][3]) for a in arms]
        except ValueError:
            continue
        if not all(math.isfinite(v) and v > 0 for v in vals):
            continue
        a, b, c, d = vals
        if not math.isclose(b / a, d / c, rel_tol=1e-5):
            notes["ratio"] = (
                f"Four-resistor difference stage has unequal ratios {b / a:.6g} and {d / c:.6g}. Check common-mode rejection as well as differential gain."
            )
    if case["topology"] == "two_buffered_rc" and len(amps) == 2 and all(d[2] == d[5] for d in amps):
        for first, last in (amps, amps[::-1]):
            if (
                first[5] == "OUT"
                and last[5] != "OUT"
                and frozenset((first[5], last[1])) in edges
                and frozenset((last[1], "0")) in caps
            ):
                notes["probe"] = (
                    "OUT is on the first buffer. Verify that the named output and load observe the final stage before tuning the cutoff."
                )
    return notes
