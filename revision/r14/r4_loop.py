"""One optional sizing event. Check model-produced branches, never substitute the resistor values."""

import re, math, sys
from copy import deepcopy
from r2_common import OUT, CASES, parse, read, save, table, statements, _spice_number, score2
from r3_sizing import extract
from r3_symbols import R3, bindings_for
from r3_synthesis import Timed, generate, netlist_engine, SimpleNamespace, EXPERTS, public_target

R4 = OUT / "revised4"


def proposal(sizing):
    data = read(sizing)
    event = data["events"][0]
    if event["status"] != "success":
        return None
    text = read(sizing.parent / "normalization.json")["normalized"]
    parts = {d[0]: d for d in statements(text)}
    target = event["result"]["resistors_ohms"]
    branches = {}
    for role, ref in data["refs"].items():
        row = parts[ref]
        branches[role] = dict(
            ref=ref, ports=row[1:3], old=_spice_number(row[3]), ohms=float(format(target[role], ".6g"))
        )
    return dict(
        branches=branches,
        inputs=event["result"]["inputs"],
        gain=data["measured"],
        target=data["target"]["value"],
    )


def check(plan, work, raw):
    norm = work / "normalization.json"
    actual = {}
    problem = ""
    ev = read(work / "score.json") if (work / "score.json").exists() else {}
    try:
        if not norm.exists():
            raise ValueError("no evaluable deck")
        text = read(norm)["normalized"]
        _, refs, args = extract(text, plan["target"])
        device = {x[0]: x for x in statements(text)}
        for role, ref in refs.items():
            row = device[ref]
            v = _spice_number(row[3])
            p = plan["branches"][role]
            actual[role] = dict(
                ref=ref,
                ports=row[1:3],
                ohms=v,
                ref_changed=ref != p["ref"],
                error_pct=100 * (v / p["ohms"] - 1),
                close=abs(v / p["ohms"] - 1) <= 0.05,
            )
        for key in ("supply_v", "load_ohms"):
            if not math.isclose(args[key], plan["inputs"][key], rel_tol=1e-6):
                problem = "changed " + key
    except (ValueError, IndexError) as exc:
        problem = str(exc)
    # In the reuse arm the comment is inside the JSON-escaped Python program.
    if raw and raw.lstrip().startswith(("{", "```json")):
        try:
            program = parse(raw).get("python")
            if isinstance(program, str):
                raw = program
        except ValueError:
            pass  # Malformed responses are already rejected during export.
    mark = re.search(r"(?im)^\s*[*#]\s*SIZE\s+(ACCEPT|REJECT|CONFLICT)\b([^\n]*)", raw or "")
    decision = mark[1].upper() if mark else "UNDECLARED"
    close = sum(v["close"] for v in actual.values())
    observed = "conflict" if problem else "adopted" if close == 4 else "not_adopted"
    if decision == "ACCEPT" and observed != "adopted":
        problem = problem or "declared ACCEPT differs from values"
    if decision == "REJECT" and observed == "adopted":
        problem = "declared REJECT differs from values"
    return dict(
        declared=decision,
        reason=mark[2][:180] if mark else "",
        observed=observed,
        conflict=problem,
        matched=close,
        actual=actual,
        gain=ev.get("measured"),
        passed=ev.get("passed", False),
    )


def directive(plan, arm, previous=None):
    p = plan["inputs"]
    marker = "*" if arm in ("full", "pure") else "#"
    values = "; ".join(
        f"{x['ref']} {role} ({' to '.join(x['ports'])}) {x['old']:.6g} -> {x['ohms']:.6g}"
        for role, x in plan["branches"].items()
    )
    warning = ""
    if previous:
        warning = "Previous verification: " + (previous["conflict"] or previous["observed"]) + ". "
        if previous["conflict"] or previous["observed"] == "adopted":
            warning += "Do not repeat the failed values blindly. "
    return (
        f"\nRepair check. {warning}Compare your next circuit against this linked local sizing proposal (ohms, old -> proposed): {values}. "
        f"Assumes unbypassed CE, {p['supply_v']:.6g} V supply and {p['load_ohms']:.6g} ohm load. Check wiring, bias headroom and interface first. "
        "If compatible, try the complete set together, preserving supply, load and branches. Verify the emitted values in ohms. If unsuitable, revise independently. "
        f"Inside the circuit source add one comment: {marker} SIZE ACCEPT, {marker} SIZE REJECT reason, or {marker} SIZE CONFLICT reason. Return the complete circuit in the required format."
    )


class LoopMeter(Timed):
    def call(self, task, arm, phase, messages, seed, **opts):
        folder = self.root / task / arm
        if phase == "generation":
            n = 1 + sum(x["task"] == task and x["arm"] == arm and x["stage"] == phase for x in self.log)
            sizing = next(folder.glob("attempt_*/sizing.json"), None)
            if sizing and (plan := proposal(sizing)):
                prev = None
                if n > int(sizing.parent.name[-1]) + 1:
                    prev = check(plan, folder / f"attempt_{n - 1}", response(folder, n - 1))
                note = directive(plan, arm, prev)
                messages = deepcopy(messages)
                messages[-1]["content"] += note
                save(
                    folder / f"generation_{n}" / "advice.json", dict(plan=plan, previous=prev, note=note)
                )
        return super().call(task, arm, phase, messages, seed, **opts)


def response(src, n):
    return read(src / f"generation_{n}/response.json")["choices"][0]["message"]["content"]


def record(folder):
    for f in folder.glob("generation_*/advice.json"):
        n = int(f.parent.name[-1])
        result = check(read(f)["plan"], folder / f"attempt_{n}", response(folder, n))
        save(f.parent / "comparison.json", result)


def probe():
    root = R4 / "probe"
    root.mkdir()
    t = "eda_007"
    rows = []
    case = CASES[t]
    arms = ["full", "pure"]
    meter = Timed(root, [t], arms, True)
    meter.cap = 2
    save(
        root / "protocol.json",
        dict(
            cap=2,
            comparison="archived R3 second turn vs same messages with only a branch verification suffix added. One repair each. Excluded from paired scores.",
            within_pct=5,
        ),
    )
    netlist_engine.component_bindings = bindings_for
    for arm in arms:
        src = R3 / "paired" / t / arm
        work = root / t / arm
        prior = read(src / "generation_2/request.json")
        old = read(src / "generation_2/meter.json")
        plan = read(src / "plan.json")
        proposal_data = proposal(src / "attempt_1/sizing.json")
        baseline = check(proposal_data, src / "attempt_2", response(src, 2))
        assert baseline["observed"] == "not_adopted"
        expert = EXPERTS[plan["circuit_type"]]()
        expert.set_targets(public_target(case))
        engine = netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)

        def call(**kw):
            assert prior["messages"] == kw["messages"] and prior["seed"] == kw["seed"]
            kw["messages"][-1]["content"] += directive(proposal_data, arm)
            return meter.call(t, arm, "generation", kw["messages"], kw["seed"])

        engine.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=call)))
        text = generate(
            engine, expert, plan, src, "full", prior["seed"] - 1, read(src / "history.json")[:1]
        )
        score2(text, case, work / "attempt_2")
        after = check(proposal_data, work / "attempt_2", response(work, 1))
        m = meter.log[-1]
        save(work / "contrast.json", dict(proposal=proposal_data, old=baseline, new=after))
        rows.append(
            dict(
                arm=arm,
                first=proposal_data["gain"],
                old=baseline["gain"],
                old_close=baseline["matched"],
                new=after["gain"],
                new_close=after["matched"],
                decision=after["declared"],
                observed=after["observed"],
                passed=after["passed"],
                input_delta=m["input"] - old["input"],
                output_delta=m["output"] - old["output"],
                total_delta=m["tokens"] - old["tokens"],
            )
        )
    table(R4 / "probe.csv", rows)
    print(rows)


if __name__ == "__main__" and sys.argv[1:] == ["--live"]:
    probe()
