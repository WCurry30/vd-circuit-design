"""Fixed R4 four-arm development protocol, separate from archived and conditional repair tests."""

import sys
from r2_common import CASES, REQUEST, TASKS, parse, read, redact, save, score2
from r2_paired import BASE, CELLS, Feedback
from r3_paired import plan_full, select, LIMITS
from r3_symbols import SignedCatalog, bindings_for, R3
from r3_synthesis import result, synth
from r4_loop import R4, LoopMeter, record
from r3_sizing import support
from r4_adapter import export, PORTS, SYNTAX


def analog(meter, task, arm, seed, folder):
    case = CASES[task]
    adapter = Feedback(
        None,
        analogcoder_root=BASE / "external/analogcoder",
        temperature=0.3,
        max_calls=3,
        ngspice="ngspice",
        timeout_seconds=90,
    )
    messages = adapter.start(case, False)
    messages[1]["content"] += SYNTAX
    selected = []
    history = []
    if arm == "reuse":
        selector = [
            dict(
                role="system",
                content='Select optional reusable cells. Return only JSON {"cells":["name"]}. An empty array is valid. No Python.',
            ),
            dict(
                role="user",
                content=case["user_requirement"]
                + "\nAvailable PySpice functions:\n"
                + "\n".join(CELLS.values())
                + "\nReturn the selection JSON only.",
            ),
        ]
        raw = (
            meter.call(task, arm, "planning", selector, seed, response_format={"type": "json_object"})
            .choices[0]
            .message.content
        )
        try:
            selected = parse(raw)["cells"]
            if (
                not isinstance(selected, list)
                or len(set(selected)) != len(selected)
                or not all(k in CELLS for k in selected)
            ):
                raise ValueError("bad selection")
        except (KeyError, TypeError, ValueError):
            return [], "cell_selection_failed"
        save(folder / "selection.json", selected)
        if selected:
            instructions = (
                "Use preloaded Python helpers for matching branches instead of writing those primitives twice. Skip a helper if its connectivity is unsuitable. Do not define, import or modify helpers. Declare instances separately. Use reference suffixes without R/C prefixes. The following definitions are already loaded:\n"
                + "\n".join(CELLS[k] for k in selected)
            )
            messages[1]["content"] = (
                messages[1]["content"].replace(
                    "6. Avoid using subcircuits.",
                    "6. Use only supplied functions for reuse. No local subcircuit definitions.",
                )
                + "\n"
                + instructions
            )
            messages[0]["content"] += " Return one JSON object with instances and python, no Markdown."
            messages[1]["content"] += (
                """\nUse {"instances":[{"name":"a selected function","args":[...]}],"python":"..."}. Give positional arguments AFTER circuit, using strings for nodes and reference suffixes (ground is "0"), numeric SI values. Use [] when no cell fits. Give complete Python code for initialization and remaining elements only. The sandbox appends the declared calls. Do not duplicate them."""
            )
            messages[1]["content"] += (
                "\nPort order: "
                + ", ".join(k + " " + PORTS[k] for k in selected)
                + ". Use distinct nodes for different ports within a cell. Values may also be SPICE strings like 10k or 10u. The JSON python field may directly construct any branches a helper cannot realize."
            )
    for n in range(1, 4):
        work = folder / f"attempt_{n}"
        work.mkdir(parents=True)
        options = {"response_format": {"type": "json_object"}} if selected else {}
        answer = (
            meter.call(task, arm, "generation", messages, seed + n - 1, **options).choices[0].message.content
        )
        text = None
        events = []
        passed = False
        try:
            text, events = export(answer, selected, work)
        except (KeyError, TypeError, ValueError) as exc:
            feedback = "Execution failed. Return a complete correction. " + redact(str(exc))[:1000]
        else:
            ev = score2(text, case, work)
            passed = ev["passed"]
            from facts12 import standard_feedback

            feedback = "" if passed else standard_feedback(work, ev)
        history.append(dict(attempt=n, deck=text, feedback=feedback, passed=passed, events=events))
        if passed:
            break
        if selected:
            feedback = (
                feedback.replace("in one Python code block", "inside the python field")
                + " Return the complete instances and python JSON object."
            )
        messages.extend([dict(role="assistant", content=answer), dict(role="user", content=feedback)])
    return history, ""


def run():
    prior = read(R3 / "paired/protocol.json")
    orders = prior["orders"]
    seeds = prior["seeds"]
    assert set(orders) == set(TASKS) and all(sorted(v) == sorted(LIMITS) for v in orders.values())
    root = R4 / "paired"
    root.mkdir()
    meter = LoopMeter(root, TASKS, list(LIMITS), True)
    meter.cap = len(TASKS) * sum(sum(v) for v in LIMITS.values())
    save(
        root / "protocol.json",
        dict(
            model=REQUEST,
            orders=orders,
            seeds=seeds,
            limits=LIMITS,
            cap=meter.cap,
            planning="fresh full 1+2; pure up to 4; reuse 1 optional selection",
            cells=CELLS,
            adoption="R3 size_ce plus shared verification after eligible CE failure. Match by circuit role within 5%, verify the actual deck. Recommendations do not change scoring.",
            repair_rate="effective recoveries / first-generation failed CE trials. First pass is not a recovery. Also report calculator-triggered recoveries.",
            adapter="both arms get identical imports and PySpice Q syntax; optional three-cell declarations checked against flat export",
            choice_rule="hold on lower effective rate or greater cost/pass vs feedback. If no unresolved scoring or transport fault and cost still higher, narrow claims; no scaling.",
            stop=prior["stop"],
            primary=prior["primary"],
            cost=prior["cost"],
            decision=prior["decision"],
            feedback="all arms: before another repair, once per trial, measured gain outside tolerance, unambiguous single CE, local size_ce only. No deck rewrite.",
        ),
    )
    catalog = SignedCatalog()
    records = []
    try:
        for t in TASKS:
            for a in orders[t]:
                folder = root / t / a
                seed = seeds[t]
                req = CASES[t]["user_requirement"]
                if a in ("full", "pure"):
                    if a == "full":
                        plan, data = plan_full(meter, t, req, seed, folder, catalog)
                    else:
                        plan, data = select(meter, t, seed, catalog)
                        if plan:
                            plan["elaborated_requirement"] = req
                    if plan:
                        save(folder / "bindings.json", bindings_for(plan["components"], data))
                    h, error = synth(meter, t, a, seed, folder, plan, data, support)
                else:
                    h, error = analog(meter, t, a, seed, folder)
                save(folder / "history.json", h)
                record(folder)
                row = result(t, a, h, error)
                save(folder / "result.json", row)
                records.append(row)
                print("record", t, a, row["effective"], flush=True)
    finally:
        save(root / "records.json", records)
        save(root / "meter.json", meter.log)


if __name__ == "__main__" and sys.argv[1:] == ["--live"]:
    run()
