"""Public repair advice. No changes to netlists, scoring, stopping or candidate ranking."""

import math, re
from r2_common import statements, read, save, _spice_number, parse
from revised_delivery import project
from r4_loop import response


def dc(d):
    return _spice_number(d[4] if d[3] == "DC" else d[3])


def validate_ce(case, text):
    rows = statements(text)
    src = [d for d in rows if d[0].startswith("V")]
    if len(src) != 2 or sum(d[1:3] == ["IN", "0"] for d in src) != 1:
        raise ValueError("ambiguous source conditions")
    devices = {d[0]: d for d in rows}
    if len(rows) != len(devices):
        raise ValueError("duplicate reference")
    for test in case["checks"]:
        cond = test["condition"]
        for key in ("dc_sources", "resistances"):
            for ref, value in cond.get(key, {}).items():
                d = devices.get(ref.upper())
                if (
                    not d
                    or (key == "resistances" and set(d[1:3]) != {"OUT", "0"})
                    or (key == "dc_sources" and d[1] in ("IN", "0"))
                    or not math.isclose(dc(d), value, rel_tol=1e-6)
                ):
                    raise ValueError(f"check the specified {ref} branch and value before sizing")


def diagnose(text, case, folder, earlier=None):
    try:
        rows = statements(text)
    except ValueError:
        return {}
    notes = {}
    pairs = {}
    resist = {}
    caps = set()
    volts = {}
    amps = []
    for d in rows:
        if len(d) < 4:
            continue
        a, b = d[1:3]
        k = d[0][0]
        if k == "V":
            pairs.setdefault(tuple(sorted((a, b))), []).append(d[0])
            if "0" in (a, b):
                try:
                    volts[a if b == "0" else b] = dc(d) * (1 if b == "0" else -1)
                except (ValueError, IndexError):
                    pass
        if k == "R":
            resist.setdefault(a, set()).add(b)
            resist.setdefault(b, set()).add(a)
        if k == "C":
            caps.add(frozenset((a, b)))
        if k == "X" and len(d) == 7 and d[-1] == "LM2904":
            amps.append(d)
    dup = [
        ",".join(refs) + " across " + "/".join(nodes) for nodes, refs in pairs.items() if len(refs) > 1
    ]
    if dup:
        notes["parallel"] = (
            "Parallel ideal voltage sources: "
            + ", ".join(dup)
            + ". Keep one drive per pair, preserving the named test sources."
        )
    for x in amps:
        _, ip, im, hi, lo, out, _ = x
        if volts.get(hi, 0) <= volts.get(lo, 0) and {hi, lo} <= (set(volts) | {"0"}):
            notes["polarity"] = f"{x[0]}: check V+ and V- terminal order and actual rail polarity."
        for node in (ip, im):
            kinds = {
                d[0][0]
                for d in rows
                if d is not x and node in d[1 : 1 + {"X": 5, "M": 4, "Q": 3}.get(d[0][0], 2)]
            }
            if node != "0" and kinds == {"C"}:
                notes["bias_" + node] = (
                    f"{x[0]} input {node} connects only to capacitors. They open at DC. Provide a DC bias return compatible with the supply and input coupling."
                )
        for node, neighbors in resist.items():
            if (
                lo == "0"
                and node not in (ip, im, hi, lo, out)
                and {hi, lo, im} <= neighbors
                and not any(frozenset((node, v)) in caps for v in (hi, lo))
            ):
                notes["divider_" + node] = (
                    f"{node} is a supply divider feeding the feedback resistor without AC bypass. Its impedance changes the gain. Check bypassing this reference to AC ground while keeping its DC bias."
                )
    if any(test["nodes"].get("load_element") == "VLOAD" for test in case["checks"]):
        leds = [d for d in rows if d[0][0] == "D" and len(d) == 4 and d[-1] == "LED"]
        sources = [d for d in rows if d[0] == "VLOAD"]
        if len(leds) == 1:
            cathode = leds[0][2]
            try:
                valid = (
                    len(sources) == 1
                    and cathode not in ("0", "OUT")
                    and sources[0][1:3] == [cathode, "OUT"]
                    and dc(sources[0]) == 0
                )
            except (ValueError, IndexError):
                valid = False
            if not valid:
                notes["ammeter"] = (
                    "VLOAD must sense current in series, not shunt OUT to ground. Use distinct nodes on the LED cathode and pass-device OUT, joined by the zero-volt sensor, positive terminal at cathode."
                )
    if (folder / "bindings.json").exists():
        try:
            spec, _ = project(text, read(folder / "retrieved.json"), read(folder / "bindings.json"))
            issues = [
                s
                for s in spec["issues"]
                if any(
                    k in s
                    for k in [
                        "model_mismatch",
                        "symbol_port_conflict",
                        "unverified_transistor",
                        "invalid_BJT_order",
                        "unresolved_binding",
                    ]
                )
            ]
            if issues:
                notes["binding"] = (
                    "Check symbol references and model ports: "
                    + ", ".join(issues[:4])
                    + ". Keep the public simulation models and use compatible references only. Do not relabel a different device."
                )
        except (ValueError, IndexError):
            pass  # malformed decks are handled by the common evaluator
    from r6c_paths import path_notes

    notes.update(path_notes(rows, case))
    if earlier:
        try:
            same = sorted(statements(earlier)) == sorted(rows)
        except ValueError:
            same = False
        if same and rows:
            notes["repeat"] = (
                "The same device statements already failed twice. Recheck the failing constraint before changing the circuit."
            )
    return notes


def rc_chain(text):
    rows = statements(text)
    if any(len(d) < 4 or d[0][0] not in "VRCX" for d in rows) or len({d[0] for d in rows}) != len(rows):
        raise ValueError("unsupported or duplicate devices")
    amps = [d for d in rows if d[0][0] == "X"]
    node = "IN"
    seen = {"0", node}
    chain = []
    if len(amps) < 2:
        raise ValueError("requires cascaded buffers")

    def one(items):
        if len(items) != 1:
            raise ValueError("ambiguous or missing stage")
        return items[0]

    def connected(n):
        return [d for d in rows if n in d[1 : 6 if d[0][0] == "X" else 3]]

    inp = one([d for d in connected(node) if d[0][0] == "V" and d[1:3] == ["IN", "0"]])
    prev = inp
    for _ in amps:
        r = one([d for d in connected(node) if d != prev])
        if r[0][0] != "R" or len(r) != 4:
            raise ValueError("loaded stage or non-series R")
        mid = r[1] if r[2] == node else r[2]
        ds = connected(mid)
        c = one([d for d in ds if d[0][0] == "C" and len(d) == 4 and "0" in d[1:3]])
        x = one([d for d in amps if len(d) == 7 and d[1] == mid and d[2] == d[5] and d[6] == "LM2904"])
        if mid in seen or x[5] in seen | {mid} or len(ds) != 3 or x[3] == x[4]:
            raise ValueError("non-isolated pole")
        rv, cv = map(_spice_number, [r[3], c[3]])
        if not all(math.isfinite(v) and v > 0 for v in [rv, cv, rv * cv]):
            raise ValueError("invalid RC")
        chain.append(dict(r=r[0], c=c[0], ohms=rv, farads=cv, ports=[node, mid, x[5]]))
        node = x[5]
        prev = x
        seen.update((node, mid))
    if node != "OUT" or any(
        d != prev and not (d[0] == "RLOAD" and "0" in d[1:3]) for d in connected(node)
    ):
        raise ValueError("unexpected output path")
    if any(set(x[3:5]) & (seen - {"0"}) for x in amps):
        raise ValueError("signal on supply pin")
    if any(
        not math.isclose(d["ohms"] * d["farads"], chain[0]["ohms"] * chain[0]["farads"], rel_tol=0.01)
        for d in chain
    ):
        raise ValueError("unequal poles")
    return chain


def rc_plan(case, work):
    target = case["targets"]
    y = read(work / "score.json").get("measured")
    x = target["value"]
    if (
        target["metric"] != "cutoff_freq_hz"
        or x <= 0
        or not isinstance(y, (int, float))
        or not math.isfinite(y)
        or abs(y - x) <= target["tolerance"] * x
    ):
        return
    try:
        chain = rc_chain(read(work / "normalization.json")["normalized"])
    except (ValueError, IndexError) as e:
        save(work / "rc_skip.json", dict(reason=str(e)))
        return
    tau = math.sqrt(2 ** (1 / len(chain)) - 1) / (2 * math.pi * x)
    for d in chain:
        d["proposed_F"] = float(f"{tau / d['ohms']:.6g}")
    return dict(stages=chain, measured=y, target=x, tau=tau)


def rc_check(plan, folder, n):
    work = folder / f"attempt_{n}"
    raw = response(folder, n)
    try:
        raw = parse(raw).get("python", raw) if raw.strip().startswith("{") else raw
    except ValueError:
        pass
    mark = re.search(r"(?im)^\s*[*#]\s*SIZE\s+(ACCEPT|CONFLICT|REJECT)\b([^\n]*)", str(raw))
    ev = read(work / "score.json") if (work / "score.json").exists() else {}
    actual = []
    problem = ""
    match = 0
    try:
        actual = rc_chain(read(work / "normalization.json")["normalized"])
        if len(actual) != len(plan["stages"]):
            raise ValueError("different stage count")
        for d, p in zip(actual, plan["stages"]):
            if not math.isclose(d["ohms"], p["ohms"], rel_tol=1e-6):
                raise ValueError("resistance changed")
            match += int(abs(d["farads"] / p["proposed_F"] - 1) <= 0.05)
    except (FileNotFoundError, ValueError, IndexError) as e:
        problem = "missing deck" if isinstance(e, FileNotFoundError) else str(e)
    observed = "conflict" if problem else "adopted" if match == len(actual) else "not_adopted"
    declared = mark[1].upper() if mark else "UNDECLARED"
    if not problem and (
        (declared == "ACCEPT" and observed != "adopted")
        or (declared == "REJECT" and observed == "adopted")
    ):
        problem = "declaration differs from emitted circuit"
    return dict(
        declared=declared,
        reason=mark[2][:180] if mark else "",
        observed=observed,
        conflict=problem,
        actual=actual,
        matched=match,
        measured=ev.get("measured"),
        passed=ev.get("passed", False),
    )


def advice(folder, case, n):
    prev = folder / f"attempt_{n - 1}"
    norm = prev / "normalization.json"
    earlier = folder / f"attempt_{n - 2}/normalization.json"
    if not norm.exists():
        return ""
    notes = diagnose(
        read(norm)["normalized"], case, folder, read(earlier)["normalized"] if earlier.exists() else None
    )
    if (prev / "sizing_skip.json").exists():
        notes["ce_skip"] = "CE calculation skipped: " + read(prev / "sizing_skip.json")["reason"]
    dest = folder / f"generation_{n}"
    if not list(folder.glob("generation_*/rc_advice.json")) and (plan := rc_plan(case, prev)):
        values = ", ".join(
            f"{d['c']} {d['farads']:.6g} -> {d['proposed_F']:.6g} F (keep {d['r']} {d['ohms']:.6g} ohm)"
            for d in plan["stages"]
        )
        notes["rc"] = (
            f"For {len(plan['stages'])} equal buffered RC poles, overall -3 dB requires RC=sqrt(2^(1/n)-1)/(2*pi*f), not each pole at the target. Check {values}. Verify the topology. If compatible try together, otherwise revise independently. Add a source comment SIZE ACCEPT, SIZE REJECT reason or SIZE CONFLICT reason."
        )
        save(dest / "rc_advice.json", plan)
    if not notes:
        return ""
    save(dest / "diagnostics.json", notes)
    return "\nRepair diagnostics for the last failed circuit:\n" + "\n".join(notes.values())
