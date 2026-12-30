"""Fresh four-arm development block, independent of the prefix and calculator probes."""

import json
import re
import sys

from r2_common import (
    CASES,
    R2,
    REQUEST,
    TASKS,
    CircuitPlannerFinal,
    SimpleNamespace,
    encoder,
    normalize_plan,
    parse,
    read,
    redact,
    save,
    score2,
    score_candidate,
)
from r2_paired import (
    BASE,
    CELLS,
    Feedback,
    Selection,
    _extract_code,
    export_code,
    feedback_message,
)
from r3_sizing import support
from r3_symbols import R3, SignedCatalog, bindings_for
from r3_synthesis import Timed, result, synth

LIMITS = {"full": (3, 3), "pure": (4, 3), "feedback": (0, 3), "reuse": (1, 3)}
FIELDS = " Give pin_count or exact symbol for connectors, and use explicit supply net names for power symbols when known. AC/DC test sources are external fixtures, never ICs. Respect the simulator contract for applicable parts (LM2904 op-amp, 2N2222 NPN, 1N4733A Zener, LED). Use a compatible symbol with verified pin roles. Do not substitute a different model."


from r5_rules import CLARIFY, count_status


class Picker(Selection):
    def __init__(self, req, cat):
        super().__init__(req, cat.lookup)
        self.specs = {}
        self.messages[0]["content"] += (
            ' Each query may also be an object {"query":"name","parameters":{"pin_count":2,"symbol":"exact symbol"}}. Fields are optional.'
            + FIELDS
        )

    def search(self, queries):
        if not isinstance(queries, list) or not queries:
            raise ValueError("invalid queries")
        answers = []
        for item in queries:
            if isinstance(item, str):
                item = {"query": item}
            if not isinstance(item, dict):
                raise ValueError("bad query")
            q = item.get("query")
            p = item.get("parameters", {})
            if not isinstance(q, str) or not q.strip() or not isinstance(p, dict):
                raise ValueError("bad query fields")
            key = "Q" + str(len(self.options) + 1)
            c = dict(search_query=q, parameters=p)
            v = self.lookup(c)
            self.options[key] = (q, v)
            self.specs[key] = p
            answers.append(
                dict(
                    query=q,
                    option=key,
                    clarify=CLARIFY if not v and count_status(c)[1] else None,
                    component={k: v.get(k) for k in ("lib_id", "pins", "description", "source_library")}
                    if v
                    else None,
                )
            )
        self.messages.extend(
            [
                dict(role="assistant", content=json.dumps(dict(queries=queries))),
                dict(role="user", content=json.dumps(answers)),
            ]
        )

    def bind(self, items):
        plan, data, _ = super().bind(items)
        for c in plan["components"]:
            c["parameters"] = self.specs[c["option"]]
            if (self.lookup(c) or {}).get("lib_id") != data[c["uid"]]["lib_id"]:
                raise ValueError(
                    f"binding conflict: {c['uid']} disagrees with {data[c['uid']]['lib_id']}. Check pin count and supply sign. Query a separate matching option for each polarity."
                )
        return plan, data, bindings_for(plan["components"], data)


def plan_full(meter, task, req, seed, folder, catalog):
    planner = CircuitPlannerFinal.__new__(CircuitPlannerFinal)
    planner.prm_model = encoder()
    planner.usage_records = []
    planner.system_prompt = (
        planner._build_system_prompt()
        + """\n按原需求添加电源和地。无源电路不额外添加电源。每个元件记录写明 uid、search_query、quantity 和 parameters。显式要求的 KiCad 符号使用准确库 ID。"""
    )
    # Capture only the legacy request construction, so provider errors cannot be swallowed.
    planner.system_prompt += FIELDS
    prompts = []

    def capture(**kw):
        prompts.append(kw)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=req), finish_reason="stop")]
        )

    planner.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=capture)))

    def send():
        kw = prompts.pop()
        kw.pop("model")
        kw.pop("extra_body", None)
        return meter.call(task, "full", "planning", **kw).choices[0].message.content.strip()

    planner._elaborate_requirement(req, seed=seed)
    summary = send()
    candidates = []
    clarification = ""
    for i in range(2):
        planner._generate_candidate(
            "Original requirement (binding):\n"
            + req
            + "\nComponent-role summary (advisory):\n"
            + summary
            + clarification,
            0.1 * (i + 1),
            seed=seed + i + 1,
        )
        answer = send()
        clean = planner._clean_and_repair_json(answer)
        try:
            data = parse(clean)
            plan = normalize_plan(data)
            if len(plan["components"]) > 64 or not all(
                isinstance(c["search_query"], str) for c in plan["components"]
            ):
                raise ValueError("invalid BOM")
        except (TypeError, ValueError, KeyError) as e:
            candidates.append(dict(index=i, error=type(e).__name__))
            continue
        if any(count_status(c)[1] for c in plan["components"]):
            clarification = "\nLibrary clarification: " + CLARIFY
        value = score_candidate(planner, summary, dict(data=data, cleaned=clean))
        candidates.append(dict(index=i, score=value, plan=plan))
    valid = [c for c in candidates if "plan" in c]
    from plan12 import choose
    best, report = choose(valid,catalog,req)
    save(folder / "decision.json", report)
    save(
        folder / "candidates.json",
        dict(summary=summary, candidates=candidates, selected=best["index"] if best else None),
    )
    if not best:
        return None, None
    plan = best["plan"]
    plan["elaborated_requirement"] = (
        "Original user requirement:\n" + req + "\n\nPlanner elaboration:\n" + summary
    )
    return plan, catalog.parts(plan)


def select(meter, task, seed, catalog):
    picker = Picker(CASES[task]["user_requirement"], catalog)
    picker.messages[0]["content"] += (
        " You have four turns including binding. Use distinct UIDs. Bind as soon as sufficient options are available."
    )
    for i in range(4):
        answer = (
            meter.call(
                task,
                "pure",
                "planning",
                picker.messages,
                seed + i,
                response_format={"type": "json_object"},
            )
            .choices[0]
            .message.content
        )
        try:
            obj = parse(answer)
            if "queries" in obj:
                if len(obj["queries"]) > 32:
                    raise ValueError("query limit")
                picker.search(obj["queries"])
                continue
            items = obj["components"]
            if (
                not isinstance(items, list)
                or len(items) > 32
                or not all(isinstance(c, dict) for c in items)
            ):
                raise ValueError("invalid components")
            plan, data, _ = picker.bind(items)
            if len(plan["components"]) > 64:
                raise ValueError("too many components")
            return plan, data
        except (ValueError, KeyError, TypeError) as e:
            picker.messages.extend(
                [
                    dict(role="assistant", content=answer),
                    dict(role="user", content="Retry with valid options: " + str(e)[:180]),
                ]
            )
    return None, None


def cells(answer, selected, work):
    obj = parse(answer)
    code = obj["python"]
    instances = obj["instances"]
    if not isinstance(code, str) or not isinstance(instances, list) or len(instances) > 12:
        raise ValueError("invalid cell payload")
    save(work / "instances.json", instances)
    calls = []
    flat = []
    for item in instances:
        k = item["name"]
        args = item["args"]
        if (
            k not in selected
            or not isinstance(args, list)
            or len(args) != (6 if k == "parallel_rc" else 7)
        ):
            raise ValueError("invalid cell signature")
        if not all(isinstance(v, str) and re.fullmatch(r"[\w.+-]+", v) for v in args[:-2]) or not all(
            type(v) in (float, int) and 0 < v < 1e18 for v in args[-2:]
        ):
            raise ValueError("invalid cell arguments")
        calls.append(k + "(circuit," + ",".join(map(repr, args)) + ")")
        r1, r2, a, b = args[:4]
        c = args[4] if k != "parallel_rc" else a
        flat.append(f"circuit.R({r1!r},{a!r},{b!r},{args[-2]!r})")
        if k == "resistor_pair":
            flat.append(f"circuit.R({r2!r},{c!r},{b!r},{args[-1]!r})")
        elif k == "rc_branch":
            flat.append(f"circuit.C({r2!r},{b!r},{c!r},{args[-1]!r})")
        else:
            flat.append(f"circuit.C({r2!r},{a!r},{b!r},{args[-1]!r})")
    text, events = export_code(code + "\n" + "\n".join(calls), selected, work / "cells")
    save(work / "events.json", events)
    if instances or events:
        direct, _ = export_code(code + "\n" + "\n".join(flat), [], work / "flat")
        same = direct == text and len(events) == len(instances) and all(x["expanded"] for x in events)
        save(work / "equivalent.json", dict(same=same))
        if not same:
            raise ValueError("cell expansion inconsistent")
    return text, events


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
    for n in range(1, 4):
        work = folder / f"attempt_{n}"
        work.mkdir(parents=True)
        options = {"response_format": {"type": "json_object"}} if selected else {}
        answer = (
            meter.call(task, arm, "generation", messages, seed + n - 1, **options)
            .choices[0]
            .message.content
        )
        text = None
        events = []
        passed = False
        try:
            if selected:
                text, events = cells(answer, selected, work)
            else:
                text, events = export_code(_extract_code(answer, "(?:python|pyspice)"), [], work)
        except (KeyError, TypeError, ValueError) as exc:
            feedback = "Execution failed. Return a complete correction. " + redact(str(exc))[:1000]
        else:
            ev = score2(text, case, work)
            passed = ev["passed"]
            feedback = "" if passed else feedback_message(ev)["content"]
            if not passed and n < 3:
                feedback += support(case, work, ev)
        history.append(dict(attempt=n, deck=text, feedback=feedback, passed=passed, events=events))
        if passed:
            break
        if selected:
            feedback += " Return the complete instances and python JSON object."
        messages.extend([dict(role="assistant", content=answer), dict(role="user", content=feedback)])
    return history, ""


def run():
    prior = read(R2 / "paired/protocol.json")
    orders = prior["orders"]
    seeds = prior["seeds"]
    assert set(orders) == set(TASKS) and all(sorted(v) == sorted(LIMITS) for v in orders.values())
    root = R3 / "paired"
    root.mkdir()
    meter = Timed(root, TASKS, list(LIMITS), True)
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
                row = result(t, a, h, error)
                save(folder / "result.json", row)
                records.append(row)
                print("record", t, a, row["effective"], flush=True)
    finally:
        save(root / "records.json", records)
        save(root / "meter.json", meter.log)


if __name__ == "__main__" and sys.argv[1:] == ["--live"]:
    run()
