"""Shared PySpice transport for both feedback arms. Retain all model-authored topology."""

import ast, json, re
from r2_common import read, save, table, parse, score2, redact, CASES, TASKS, _spice_number
from r3_paired import cells, export_code, _extract_code
from r4_loop import R3, R4, response

PRELUDE = "from PySpice.Spice.Netlist import Circuit\nfrom PySpice.Unit import *\n"
SYNTAX = "\nThe Circuit class and PySpice units are preloaded. Create the instance first with circuit = Circuit('design') in every complete answer before any circuit.* or helper calls. Use circuit.Q(ref, collector, base, emitter, model='2N2222') for the shared NPN. Return construction only, no simulation."
PORTS = {
    "parallel_rc": "R(a,b), C(a,b)",
    "resistor_pair": "R(a,b), R(c,b)",
    "rc_branch": "R(a,b), C(b,c)",
}


def adapt_python(code):
    if not isinstance(code, str):
        raise ValueError("python must be a string")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(str(exc)) from exc
    edits = []
    lines = code.splitlines(keepends=True)
    insert = []
    cut = len(lines)
    for stmt in tree.body:
        for node in ast.walk(stmt):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            v = node.func.value
            if not isinstance(v, ast.Name) or v.id != "circuit":
                continue
            if node.func.attr == "simulator":
                cut = min(cut, stmt.lineno - 1)
            if node.func.attr == "Q" and len(node.args) == 5 and not node.keywords:
                last = node.args[-1]
                if isinstance(last, ast.Constant) and last.value == "2N2222":
                    insert.append((last.lineno - 1, last.col_offset))
    for i, col in sorted(insert, reverse=True):
        b = lines[i].encode()
        lines[i] = (b[:col] + b"model=" + b[col:]).decode()
        edits.append("Q keyword")
    if cut < len(lines):
        edits.append("stop before simulator, append cells before export")
    return PRELUDE + "".join(lines[:cut]), edits


def value(x):
    if type(x) in (int, float) and 0 < x < 1e18:
        return x
    if isinstance(x, str) and re.fullmatch(
        r"(?i)(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+|meg|[kmunp])?", x.strip()
    ):
        num = _spice_number(x.strip())
        if 0 < num < 1e18:
            return num
    raise ValueError(
        "Expected positive SI number or SPICE multiplier such as 4.7k or 10u, without units."
    )


def export(answer, selected, work):
    if not selected:
        code, edits = adapt_python(_extract_code(answer, "(?:python|pyspice)"))
        save(work / "adapter.json", dict(edits=edits))
        return export_code(code, [], work)
    obj = parse(answer)
    items = obj["instances"]
    obj["python"], edits = adapt_python(obj["python"])
    if not isinstance(items, list) or len(items) > 12:
        raise ValueError("Use an array of 0 to 12 instances")
    issues = []
    for item in items:
        name = item["name"]
        args = item["args"]
        if (
            name not in selected
            or not isinstance(args, list)
            or len(args) != (6 if name == "parallel_rc" else 7)
        ):
            raise ValueError("Use an available helper with its exact argument count after circuit")
        for i in [-2, -1]:
            if isinstance(args[i], str):
                edits.append([name, args[i], value(args[i])])
            args[i] = value(args[i])
        for i in range(2, len(args) - 2):
            if type(args[i]) is int and args[i] >= 0:
                args[i] = str(args[i])
        nodes = args[2:-2]
        if not all(isinstance(x, str) and re.fullmatch(r"[\w.+-]+", x) for x in nodes):
            raise ValueError("Use plain node names")
        if len({x.upper() for x in nodes}) != len(nodes):
            issues.append(
                f"{name} {nodes} requires distinct ports for {PORTS[name]}. Check for a shorted element; use explicit primitives if no helper fits."
            )
    save(work / "adapter.json", dict(edits=edits, issues=issues, instances=items))
    if issues:
        raise ValueError(" ".join(issues))
    return cells(json.dumps(obj), selected, work)


def replay():
    items = []
    for t in TASKS:
        for arm in ("feedback", "reuse"):
            src = R3 / "paired" / t / arm
            sel = read(src / "selection.json") if arm == "reuse" else []
            for n, h in enumerate(read(src / "history.json"), 1):
                work = R4 / "adapter" / t / arm / f"attempt_{n}"
                work.mkdir(parents=True)
                text = None
                outcome = None
                error = ""
                events = []
                try:
                    text, events = export(response(src, n), sel, work)
                except (KeyError, TypeError, ValueError) as exc:
                    error = redact(str(exc))[:300]
                if text:
                    outcome = score2(text, CASES[t], work)["passed"]
                if h["deck"]:
                    assert text == h["deck"] and outcome == h["passed"], (t, arm, n)
                items.append(
                    dict(
                        task=t,
                        arm=arm,
                        n=n,
                        old_deck=bool(h["deck"]),
                        new_deck=bool(text),
                        old_joint=h["passed"],
                        new_joint=outcome,
                        events=len(events),
                        error=error,
                    )
                )
    assert len(items) == 14
    for x in ("10k", "100k", "4.7k", "10u"):
        assert value(x) > 0
    for x in ("-1", "1kOhm", "1mm", True, "nan"):
        try:
            value(x)
        except ValueError:
            pass
        else:
            raise AssertionError(x)
    # Isolate the model keyword issue from the simultaneous short circuit in the CE instances.
    src = R3 / "paired/eda_007/reuse"
    obj = parse(response(src, 1))
    py, edits = adapt_python(obj["python"])
    assert "Q keyword" in edits
    text, _ = export_code(py, [], R4 / "adapter" / "keyword_only")
    assert any(s.upper().startswith("Q1 ") and "2N2222" in s for s in text.splitlines())
    table(R4 / "adapter.csv", items)
    print(len(items), sum(i["new_deck"] for i in items))


if __name__ == "__main__":
    replay()
