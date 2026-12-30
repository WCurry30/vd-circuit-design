"""Additional parameterized cells. No task, label, sizing or fixture lookup."""

import ast
import json
import re
from collections import Counter
from copy import deepcopy
import r4_adapter as adapter
import r4_paired as paired
from r2_paired import export_code
from r2_common import save, parse

ACTIVE = {
    "voltage_follower": """def voltage_follower(circuit, ref_x, inp, out, vplus, vminus):
    circuit.X(ref_x, 'LM2904', inp, out, vplus, vminus, out)
""",
    "opamp_feedback": """def opamp_feedback(circuit, ref_x, ref_a, ref_b, plus, minus, out, vplus, vminus, other, r_a, r_b):
    circuit.X(ref_x, 'LM2904', plus, minus, vplus, vminus, out)
    circuit.R(ref_a, other, minus, r_a)
    circuit.R(ref_b, out, minus, r_b)
""",
    "npn_stage": """def npn_stage(circuit, ref_q, ref_c, ref_e, collector, base, emitter, high, low, r_c, r_e):
    circuit.Q(ref_q, collector, base, emitter, model='2N2222')
    circuit.R(ref_c, high, collector, r_c)
    circuit.R(ref_e, emitter, low, r_e)
""",
    "nmos_stage": """def nmos_stage(circuit, ref_m, ref_s, drain, gate, source, low, r_s):
    circuit.M(ref_m, drain, gate, source, source, model='EDA_NMOS', w=10e-6, l=1e-6)
    circuit.R(ref_s, source, low, r_s)
""",
}
# Number of suffixes, number of SI values. Only NMOS geometry is fixed by the public interface.
SPEC = {
    "voltage_follower": ("X", 0),
    "opamp_feedback": ("XRR", 2),
    "npn_stage": ("QRR", 2),
    "nmos_stage": ("MR", 1),
    "resistor_pair": ("RR", 2),
    "rc_branch": ("RC", 2),
    "parallel_rc": ("RC", 2),
}
PORTS = {
    "voltage_follower": "LM2904(inp,out,vplus,vminus,out)",
    "opamp_feedback": "LM2904(plus,minus,vplus,vminus,out), R(other,minus), R(out,minus)",
    "npn_stage": "NPN(collector,base,emitter), R(high,collector), R(emitter,low)",
    "nmos_stage": "NMOS(drain,gate,source,source), R(source,low)",
}


def flat(name, a):
    # Independent primitive expansion for a second sandbox run.
    if name == "voltage_follower":
        x, p, o, v, w = a
        return [f"circuit.X({x!r}, 'LM2904', {p!r}, {o!r}, {v!r}, {w!r}, {o!r})"]
    if name == "opamp_feedback":
        x, i, j, p, n, o, v, w, t, r, s = a
        return [
            f"circuit.X({x!r}, 'LM2904', {p!r}, {n!r}, {v!r}, {w!r}, {o!r})",
            f"circuit.R({i!r},{t!r},{n!r},{r})",
            f"circuit.R({j!r},{o!r},{n!r},{s})",
        ]
    if name == "npn_stage":
        x, i, j, c, b, e, h, l, r, s = a
        return [
            f"circuit.Q({x!r},{c!r},{b!r},{e!r},model='2N2222')",
            f"circuit.R({i!r},{h!r},{c!r},{r})",
            f"circuit.R({j!r},{e!r},{l!r},{s})",
        ]
    if name == "nmos_stage":
        x, i, d, g, s, l, r = a
        return [
            f"circuit.M({x!r},{d!r},{g!r},{s!r},{s!r},model='EDA_NMOS',w=1e-5,l=1e-6)",
            f"circuit.R({i!r},{s!r},{l!r},{r})",
        ]
    i, j, x, y = a[:4]
    z = a[4] if name != "parallel_rc" else x
    op = "R" if name == "resistor_pair" else "C"
    m, n = (z, y) if name in ("resistor_pair", "parallel_rc") else (y, z)
    return [
        f"circuit.R({i!r},{x!r},{y!r},{a[-2]})",
        f"circuit.{op}({j!r},{m!r},{n!r},{a[-1]})",
    ]


def export(answer, selected, work):
    if not selected:
        return adapter.export(answer, selected, work)
    obj = deepcopy(parse(answer))
    items = obj["instances"]
    if not isinstance(items, list) or len(items) > 12:
        raise ValueError("Use an array of 0 to 12 instances")
    edits = []
    for index, item in enumerate(items):
        name = item["name"]
        args = item["args"]
        if name not in selected or not isinstance(args, list):
            raise ValueError(
                "Use an available helper with its exact argument count after circuit"
            )
        expected = len(ast.parse(paired.CELLS[name]).body[0].args.args) - 1
        if len(args) == expected + 1 and args[0] == "circuit":
            edits.append(index)
            del args[0]
        if len(args) != expected:
            raise ValueError(
                "Use an available helper with its exact argument count after circuit"
            )
    if edits:
        save(work / "adapter_delta.json", dict(removed=edits, selected=selected))
    if not any(i["name"] in ACTIVE for i in items):
        return adapter.export(json.dumps(obj), selected, work)
    code, changes = adapter.adapt_python(obj["python"])
    calls = []
    direct = []
    events = []
    for item in items:
        name = item["name"]
        args = item["args"]
        prefix, n = SPEC[name]
        stop = len(args) - n
        for i in range(stop, len(args)):
            args[i] = adapter.value(args[i])
        for i in range(len(prefix), stop):
            if type(args[i]) is int and args[i] >= 0:
                args[i] = str(args[i])
        if not all(
            isinstance(v, str) and re.fullmatch(r"[\w.+-]+", v) for v in args[:stop]
        ):
            raise ValueError("Use plain node names and reference suffixes")
        nodes = args[len(prefix) : stop]
        if len(set(x.upper() for x in nodes)) != len(nodes):
            raise ValueError(
                f"{name} {nodes} requires distinct ports for {paired.PORTS[name]}. Check for a shorted element; use explicit primitives if no helper fits."
            )
        calls.append(name + "(circuit," + ",".join(map(repr, args)) + ")")
        direct.extend(flat(name, args))
        events.append(dict(cell=name, refs=[p + s for p, s in zip(prefix, args)]))
    save(work / "adapter.json", dict(edits=changes, instances=items))
    save(work / "instances.json", items)
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(str(exc)) from exc
    if any(
        isinstance(node, ast.FunctionDef) and node.name in selected
        for node in ast.walk(tree)
    ):
        raise ValueError("Do not redefine supplied helpers.")
    text, _ = export_code(
        "\n".join([*(paired.CELLS[k] for k in selected), code, *calls]),
        [],
        work / "cells",
    )
    plain, _ = export_code("\n".join([code, *direct]), [], work / "flat")
    counts = Counter(line.split()[0] for line in text.splitlines() if line.strip())
    for e in events:
        e["expanded"] = all(counts[r] == 1 for r in e["refs"])
    same = plain == text and all(e["expanded"] for e in events)
    save(work / "events.json", events)
    save(work / "equivalent.json", dict(same=same))
    if not same:
        raise ValueError("cell expansion inconsistent")
    return text, events


def install():
    paired.CELLS.update(ACTIVE)
    paired.PORTS.update(PORTS)
    paired.export = export
