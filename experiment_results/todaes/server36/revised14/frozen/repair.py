"""Read-only circuit checks. Use only the public requirement, cutoff and emitted device statements."""

import math, re
from r2_common import statements, _spice_number
from r6_feedback import rc_chain


def one(items):
    if len(items) != 1:
        raise ValueError("ambiguous edge")
    return items[0]


def positive(s):
    v = _spice_number(s)
    if not math.isfinite(v) or v <= 0:
        raise ValueError("nonpositive component")
    return v


def edge(d):
    return set(d[1:3])


def driven(rows):
    return {
        x[5]
        for x in rows
        if len(x) == 7 and x[0].startswith("X") and x[-1] == "LM2904" and x[2] == x[5] and x[1] != x[2]
    }


def section(rows, fc):
    # A single isolated RC ladder driving a voltage follower. No extra stages or shunt loads on the ladder.
    if len({d[0] for d in rows}) != len(rows) or any(len(d) < 4 or d[0][0] not in "VRCX" for d in rows):
        raise ValueError("unsupported")
    x = one([d for d in rows if d[0][0] == "X"])
    if len(x) != 7 or x[-1] != "LM2904" or x[2] != x[5] or x[5] != "OUT":
        raise ValueError("not follower")
    _, b, _, hi, lo, z, _ = x
    src = [d for d in rows if d[0][0] == "V"]
    if len(src) != 3 or {frozenset(edge(d)) for d in src} != {frozenset((v, "0")) for v in (hi, lo, "IN")}:
        raise ValueError("sources")
    rs = [d for d in rows if d[0][0] == "R" and edge(d) != {z, "0"}]
    if len(rs) != 2:
        raise ValueError("extra resistors")
    r1 = one([d for d in rs if "IN" in edge(d)])
    a = one(list(edge(r1) - {"IN"}))
    if len({a, b, z, "IN", hi, lo, "0"}) != 7:
        raise ValueError("short")
    r2 = one([d for d in rs if edge(d) == {a, b}])
    cs = [d for d in rows if d[0][0] == "C" and not edge(d) <= {hi, lo, "0"}]
    if len(cs) != 2 or any(len(d) != 4 for d in rs + cs):
        raise ValueError("unmodeled path")
    cf, cg = [one([d for d in cs if edge(d) in ({p, z}, {p, "0"})]) for p in (a, b)]
    u, v = positive(r1[3]), positive(r2[3])
    w = 2 * math.pi * fc
    shunt = math.sqrt(2) / (w * (u + v))
    feedback = 1 / (w * w * u * v * shunt)
    return [item(r1, cf, a, z, feedback), item(r2, cg, b, "0", shunt)]


def item(r, c, a, b, f):
    return dict(
        r=r[0],
        ohm=positive(r[3]),
        c=c[0],
        old=sorted(edge(c)),
        ports=sorted([a, b]),
        farads=positive(c[3]),
        proposal=f,
    )


def propose(text, req, metric, fc):
    if (
        metric != "cutoff_freq_hz"
        or not isinstance(fc, (int, float))
        or not 0 < fc < math.inf
        or not re.search("low[ -]?pass", req, re.I)
    ):
        return
    if re.search("high[ -]?pass|band[ -]?(?:pass|stop)|notch|bessel|cheby|elliptic", req, re.I):
        return
    try:
        rows = statements(text)
        if re.search(r"\bbutterworth\b", req, re.I) and re.search(
            r"unity[ -]?gain|voltage follower", req, re.I
        ):
            parts = section(rows, fc)
            kind = "Butterworth"
        elif re.search(r"\bRC\b", req, re.I) and re.search("buffer|follower", req, re.I):
            chain = rc_chain(text)
            kind = "cascade"
            tau = math.sqrt(2 ** (1 / len(chain)) - 1) / (2 * math.pi * fc)
            refs = {d[0]: d for d in rows}
            parts = [item(refs[d["r"]], refs[d["c"]], d["ports"][1], "0", tau / d["ohms"]) for d in chain]
        else:
            return
        if any(not math.isfinite(p["proposal"]) or p["proposal"] <= 0 for p in parts):
            return
        if all(
            p["ports"] == p["old"] and math.isclose(p["farads"], p["proposal"], rel_tol=0.01) for p in parts
        ):
            return
        rails = {pin for d in rows if d[0][0] == "X" for pin in d[3:5]} - {"0"}
        sources = {
            d[0]: next(iter(edge(d) - {"0"}))
            for d in rows
            if d[0][0] == "V" and "0" in edge(d) and len(edge(d)) == 2
        }
        return dict(
            kind=kind, fc=fc, parts=parts, check_rails=sorted(rails - set(sources.values())), sources=sources
        )
    except (ValueError, IndexError, ArithmeticError):
        return


def render(plan):
    lines = [
        "Ideal buffer estimate for %.7g Hz. Check by terminal role, independent of reference names."
        % plan["fc"]
    ]
    if plan["check_rails"]:
        lines.insert(
            0,
            f"Check supply wiring before sizing. Rails {plan['check_rails']} lack a direct grounded supply. Source references and actual nodes: {plan['sources']}. A source label does not create a net.",
        )
    if plan["kind"] == "Butterworth":
        lines.append(
            "Unity second order: Q=1/sqrt(2), Cshunt=sqrt(2)/(2*pi*f*(Ra+Rb)), Cfeedback=1/((2*pi*f)^2*Ra*Rb*Cshunt)."
        )
    else:
        lines.append("Equal isolated poles: RC=sqrt(2^(1/n)-1)/(2*pi*f).")
    for p in plan["parts"]:
        lines.append(
            f"Keep {p['r']} {p['ohm']:.7g} ohm; {p['c']} {' '.join(p['old'])} {p['farads'] * 1e9:.7g} nF -> {p['c']} {' '.join(p['ports'])} {p['proposal'] * 1e9:.7g} nF ({p['proposal']:.7g} F)."
        )
    lines.append(
        "If compatible apply together, preserving the other branches. Check the emitted endpoints and SI units. Include a source comment SIZE ACCEPT, SIZE REJECT reason or SIZE CONFLICT reason. Return the complete corrected design as required."
    )
    return "\n".join(lines)


def update(text, req, target, notes, bias_only=False):
    try:
        outs = driven(statements(text))
    except (ValueError, IndexError):
        outs = set()
    drop = [key for key in notes if key.startswith("bias_") and key[5:] in outs]
    plan = None if bias_only else propose(text, req, target["metric"], target["value"])
    revised = {k: v for k, v in notes.items() if k not in drop}
    if plan:
        revised.pop("rc", None)
        revised["design_check"] = render(plan)
    return revised, dict(dropped=drop, plan=plan)
