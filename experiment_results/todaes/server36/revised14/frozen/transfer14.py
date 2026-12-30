"""Public structural tests. No values or identifiers of individual tasks."""

from itertools import permutations
from revision_spec import statements

SCOPES = {
    "summer": "Two independent voltage inputs VIP at INP and VIN at INN to ground feed separate resistors to one inverting summing node. Ground the positive input and use resistive feedback from OUT.",
    "instrumentation": "Use two non-inverting input stages driven by INP and INN with local resistor feedback, one gain resistor bridging the negative inputs, then a four-resistor subtractor at OUT with positive weight on the INP path. VIP drives INP, VIN drives INN.",
    "differentiator": "Ground the positive input. Use one capacitor and one limiting resistor in series from IN to the inverting input in either order, with resistive feedback from OUT.",
    "common_collector": "One common-collector NPN stage with collector at VCC, resistive base divider across VCC and ground, DC emitter resistor to ground and input and output coupling capacitors. All NPN devices must have Vc > Vb > Ve at the operating point.",
    "series_resonance": "Use a single series LC branch from IN to OUT in either order, terminated only by RLOAD to ground. Use no extra components or supplies.",
}


def checks(deck, kind):
    rows = statements(deck)

    def edge(k, x, y):
        return x != y and any(r[0].startswith(k) and set(r[1:3]) == {x, y} for r in rows)

    def R(x, y):
        return edge("R", x, y)

    def C(x, y):
        return edge("C", x, y)

    amps = [r for r in rows if r[0].startswith("X") and len(r) >= 7 and r[6] == "LM2904"]
    signals = {"VIP": "INP", "VIN": "INN"} if kind in ("summer", "instrumentation") else {"VIN": "IN"}
    rails = [] if kind == "series_resonance" else ["VCC"] if kind == "common_collector" else ["VCC", "VEE"]
    expected = set(signals) | set(rails)
    result = {
        "sources": {r[0] for r in rows if r[0][0] in "VI"} == expected
        and all(any(r[0] == src and r[1:3] == [node, "0"] for r in rows) for src, node in signals.items())
    }
    private = {n for r in rows for n in r[1:3]} - {"0", "IN", "OUT", "VCC", "VEE", "INP", "INN"}
    if kind == "summer":
        valid = len(amps) == 1 and any(
            a[1] == "0"
            and a[2] in private
            and a[5] == "OUT"
            and all(R(a[2], n) for n in ("INP", "INN", "OUT"))
            for a in amps
        )
    elif kind == "instrumentation":
        valid = len(amps) == 3 and any(
            a[1] == "INP"
            and b[1] == "INN"
            and c[5] == "OUT"
            and len({a[2], b[2], a[5], b[5], c[1], c[2]} & private) == 6
            and R(a[2], a[5])
            and R(b[2], b[5])
            and R(a[2], b[2])
            and R(a[5], c[1])
            and R(c[1], "0")
            and R(b[5], c[2])
            and R(c[2], "OUT")
            for a, b, c in permutations(amps)
        )
    elif kind == "differentiator":
        valid = len(amps) == 1 and any(
            a[1] == "0"
            and a[5] == "OUT"
            and a[2] in private
            and R(a[2], "OUT")
            and (R("IN", x) and C(x, a[2]) or C("IN", x) and R(x, a[2]))
            for a in amps
            for x in private
        )
    elif kind == "common_collector":
        q = [r for r in rows if r[0].startswith("Q") and len(r) >= 5 and r[4] == "2N2222"]
        valid = len(q) == 1 and any(
            a[1] == "VCC"
            and len({a[2], a[3]} & private) == 2
            and R("VCC", a[2])
            and R(a[2], "0")
            and R(a[3], "0")
            and C("IN", a[2])
            and C(a[3], "OUT")
            for a in q
        )
    elif kind == "series_resonance":
        valid = len(rows) == 4 and any(
            C("IN", x) and edge("L", x, "OUT") or edge("L", "IN", x) and C(x, "OUT") for x in private
        )
    else:
        raise ValueError(kind)
    result[kind] = valid
    return result
