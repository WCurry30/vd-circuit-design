"""One optional local CE calculation. Never rewrite a model deck or change the gate."""

import json
import math
import sys


from r2_common import (
    CASES,
    R2,
    _spice_number,
    read,
    save,
    score2,
    statements,
    table,
)
from r2_paired import (
    EXPERTS,
    SimpleNamespace,
    bindings_for,
    generate,
    netlist_engine,
    public_target,
)
from r3_symbols import R3
from r3_synthesis import Timed

# r2_common loads the project development modules on the server.
from sizing_tool import SizingTool


def extract(text, target):
    lines = statements(text)
    if any(row[0][0] not in "VQRC" for row in lines):
        raise ValueError("unsupported device")

    def one(rows):
        if len(rows) != 1:
            raise ValueError("missing or ambiguous branch")
        return rows[0]

    q = one([row for row in lines if row[0].startswith("Q")])
    if len(q) != 5 or q[-1] != "2N2222":
        raise ValueError("unsupported model")
    c, b, e = q[1:4]
    source = one([r for r in lines if r[0].startswith("V") and r[1] != "IN" and r[2] == "0"])
    v = source[1]
    supply = _spice_number(source[4] if source[3] == "DC" else source[3])
    if len({c, b, e, v, "IN", "OUT", "0"}) != 7:
        raise ValueError("nonstandard CE ports")

    def edge(k, a, b):
        return one([r for r in lines if r[0].startswith(k) and set(r[1:3]) == {a, b}])

    if sum(r[0].startswith("C") for r in lines) != 2 or sum(r[0].startswith("R") for r in lines) != 5:
        raise ValueError("extra path or bypass")
    edge("C", "IN", b)
    edge("C", c, "OUT")
    load = edge("R", "OUT", "0")
    branches = dict(
        collector=edge("R", v, c),
        emitter=edge("R", e, "0"),
        bias_upper=edge("R", v, b),
        bias_lower=edge("R", b, "0"),
    )
    resistance = _spice_number(branches["collector"][3])
    rl = _spice_number(load[3])
    if not all(math.isfinite(x) and x > 0 for x in [supply, resistance, rl, -target]):
        raise ValueError("invalid design inputs")
    return (
        v,
        {k: r[0] for k, r in branches.items()},
        dict(
            supply_v=supply,
            gain_magnitude=-target,
            load_ohms=rl,
            collector_current_a=supply / (2 * resistance),
        ),
    )


def support(case, work, ev, enabled=True):
    if case["topology"] not in ("ce", "degenerated_ce") or ev["passed"]:
        return ""
    if any(work.parent.glob("attempt_*/sizing.json")):
        return ""
    y = ev.get("measured")
    target = case["targets"]
    x = target["value"]
    if (
        not isinstance(y, (int, float))
        or not math.isfinite(y)
        or abs(y - x) <= target["tolerance"] * abs(x)
    ):
        return ""
    try:
        from r6_feedback import validate_ce

        text = read(work / "normalization.json")["normalized"]
        v, refs, args = extract(text, x)
        validate_ce(case, text)
    except (ValueError, IndexError) as exc:
        save(work / "sizing_skip.json", dict(reason=str(exc)))
        return ""
    note = (
        "\nUse VCC consistently as the positive supply net instead of " + v + "." if v != "VCC" else ""
    )
    tool = SizingTool()
    extra = ""
    if enabled:
        tool.execute(name="size_ce", arguments=json.dumps(args), call_id="repair_" + work.name)
        event = tool.events[0]
        if event["status"] == "success":
            r = event["result"]["resistors_ohms"]
            extra = (
                "\nLocal CE calculation (unbypassed, half-supply collector voltage, actual load, beta=100): "
                + ", ".join(f"{refs[k]} ({k}) {r[k]:.6g} ohm" for k in refs)
                + ". Recheck bias and gain. Return the complete revised circuit."
            )
    save(
        work / "sizing.json",
        dict(
            measured=y,
            target=target,
            enabled=enabled,
            refs=refs,
            events=tool.events,
            common=note,
            extra=extra,
        ),
    )
    return note + extra
