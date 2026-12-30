"""Post-pilot sensitivity for an AC-coupled output without an external resistor.
Only calculator arithmetic uses the open-load limit. The evaluator sees the generated circuit unchanged.
"""

import sys, json, math
from copy import deepcopy
from r2_common import read, save, table, statements, _spice_number, CASES, score2, redact
from r4_loop import R4, Timed, proposal, directive
from r3_synthesis import result
from r3_sizing import SizingTool
from r4_adapter import export
from r2_paired import feedback_message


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

    if sum(r[0].startswith("C") for r in lines) != 2 or sum(r[0].startswith("R") for r in lines) not in (
        4,
        5,
    ):
        raise ValueError("extra path or bypass")
    edge("C", "IN", b)
    edge("C", c, "OUT")
    loaded = sum(r[0].startswith("R") for r in lines) == 5
    load = edge("R", "OUT", "0") if loaded else None
    branches = dict(
        collector=edge("R", v, c),
        emitter=edge("R", e, "0"),
        bias_upper=edge("R", v, b),
        bias_lower=edge("R", b, "0"),
    )
    resistance = _spice_number(branches["collector"][3])
    rl = _spice_number(load[3]) if loaded else resistance * 1e12
    if not all(math.isfinite(x) and x > 0 for x in [supply, resistance, rl, -target]):
        raise ValueError("invalid design inputs")
    return (
        loaded,
        v,
        {k: r[0] for k, r in branches.items()},
        dict(
            supply_v=supply,
            gain_magnitude=-target,
            load_ohms=rl,
            collector_current_a=supply / (2 * resistance),
        ),
    )


def eligible(work, case):
    if case["topology"] != "ce" or not (work / "score.json").exists():
        return None
    if any(x.get("condition") for x in case["checks"]):
        return None
    ev = read(work / "score.json")
    target = case["targets"]["value"]
    y = ev.get("measured")
    if (
        ev["passed"]
        or not isinstance(y, (int, float))
        or not math.isfinite(y)
        or abs(y - target) <= abs(target) * case["targets"]["tolerance"]
    ):
        return None
    try:
        loaded, rail, refs, args = extract(read(work / "normalization.json")["normalized"], target)
    except (ValueError, IndexError):
        return None
    if loaded:
        return None
    return rail, refs, args


def run(live):
    t = "eda_007"
    case = CASES[t]
    src = R4 / "paired" / t
    eligible_arms = []
    for folder in sorted(src.iterdir()):
        history = read(folder / "history.json")
        for n in range(1, len(history)):
            if eligible(folder / f"attempt_{n}", case):
                eligible_arms.append([folder.name, n])
                break
    print("New eligibility", eligible_arms, flush=True)
    if not live:
        return
    # The optional repair is limited to the observed affected branch; no other trial can be resampled.
    assert eligible_arms == [["feedback", 1]]
    root = R4 / "open"
    root.mkdir()
    arm = "feedback"
    folder = src / arm
    d = folder / "attempt_1"
    rail, refs, args = eligible(d, case)
    assert rail == "VCC"
    save(
        root / "protocol.json",
        dict(
            affected=eligible_arms,
            post_hoc=True,
            rule="all CE arms, allow exactly the same stage with external output resistor absent and no external condition. Approximate open circuit by 1e12 x Rc only in size_ce, never add a device. Preserve original scores.",
            cap=2,
            source="paired/eda_007/feedback/attempt_1",
            stop="same seeds and stopping rule. Keep first draft, bill all new calls separately.",
        ),
    )
    tool = SizingTool()
    tool.execute(name="size_ce", arguments=json.dumps(args), call_id="open_ce")
    event = tool.events[0]
    assert event["status"] == "success"
    work = root / t / arm
    prior = read(d / "normalization.json")
    save(work / "attempt_1/normalization.json", prior)
    ev = read(d / "score.json")
    s = work / "attempt_1/sizing.json"
    save(s, dict(events=tool.events, refs=refs, target=case["targets"], measured=ev["measured"]))
    plan = proposal(s)
    meter = Timed(root, [t], [arm], True)
    meter.cap = 2
    orig = read(folder / "generation_2/request.json")
    messages = orig["messages"]
    h = read(folder / "history.json")[:1]
    out = []
    prev = None
    for n in [2, 3]:
        note = directive(plan, arm, prev).replace(
            f"{args['load_ohms']:.6g} ohm load", "no external output load"
        )
        assert "no external output load" in note
        req = deepcopy(messages)
        req[-1]["content"] += note
        answer = meter.call(t, arm, "generation", req, orig["seed"] + n - 2).choices[0].message.content
        loc = work / f"attempt_{n}"
        loc.mkdir()
        text = None
        matched = 0
        values = {}
        conflict = ""
        ev = {}
        try:
            text, _ = export(answer, [], loc)
        except (ValueError, KeyError, TypeError) as exc:
            feedback = "Execution failed. Return a complete correction. " + redact(str(exc))[:1000]
            conflict = "no deck"
        else:
            ev = score2(text, case, loc)
            feedback = "" if ev["passed"] else feedback_message(ev)["content"]
            try:
                normalized = read(loc / "normalization.json")["normalized"]
                loaded, v, rr, aa = extract(normalized, plan["target"])
                dev = {r[0]: r for r in statements(normalized)}
                if loaded or aa["supply_v"] != args["supply_v"]:
                    conflict = "supply or load changed"
                for role, ref in rr.items():
                    values[role] = _spice_number(dev[ref][3])
                    matched += abs(values[role] / plan["branches"][role]["ohms"] - 1) <= 0.05
            except (ValueError, IndexError) as exc:
                conflict = str(exc)
        prev = dict(
            conflict=conflict,
            observed="conflict" if conflict else "adopted" if matched == 4 else "not_adopted",
        )
        h.append(dict(deck=text, passed=ev.get("passed", False), feedback=feedback, attempt=n))
        out.append(
            dict(
                n=n,
                old_gain=read(folder / f"attempt_{n}/score.json")["measured"],
                gain=ev.get("measured"),
                passed=h[-1]["passed"],
                decision=next((x for x in answer.splitlines() if x.strip().startswith("# SIZE")), ""),
                matched=matched,
                actual=json.dumps(values),
                **prev,
            )
        )
        if h[-1]["passed"]:
            break
        messages.extend([dict(role="assistant", content=answer), dict(role="user", content=feedback)])
    save(work / "history.json", h)
    save(work / "result.json", result(t, arm, h))
    table(R4 / "open.csv", out)
    print(out)


if __name__ == "__main__":
    run(sys.argv[1:] == ["--live"])
