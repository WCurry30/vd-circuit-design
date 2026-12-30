"""Exploratory additional repair after path screening. Do not merge with the single-repair endpoint."""

from copy import deepcopy
from r7_run import (
    R7,
    SRC,
    CASES,
    read,
    save,
    names,
    netlist_engine,
    bindings_for,
    EXPERTS,
    generate,
    ArchiveClient,
    RequestCaptured,
    public_target,
    Timed,
    score2,
    export,
    result,
)
from r6_feedback import advice, rc_check
from r6_audit import stats, ledger
from r2_common import table, redact, statements
from r4_paired import feedback_message
from r6c_paths import path_notes
import sys

root = R7 / "continuation"


def prepare():
    cases = read(R7 / "design.json")["diagnostics"]
    assert len(cases) == 4
    save(
        root / "design.json",
        dict(
            cases=cases,
            cap=8,
            reason="Exploratory follow-up after no single-repair successes. Continue both conditions once from their own response. Same R6b template and calculator. Retain earlier prompt history. New port checks only in new.",
        ),
    )
    for q in cases:
        t = q["task"]
        a = q["arm"]
        case = CASES[t]
        src = SRC / t / a
        for mode in ["old", "new"]:
            prev = R7 / "paths" / mode / t / a
            first = read(src / "history.json")[0]
            second = read(prev / "history.json")[-1]
            ev = read(prev / "attempt_1/score.json")
            assert not ev["passed"]
            shadow = root / "inputs" / mode / t / a
            for p in ["retrieved.json", "bindings.json", "attempt_1/normalization.json"]:
                if (src / p).exists():
                    save(shadow / p, read(src / p))
            for p in ["normalization.json", "score.json"]:
                save(shadow / "attempt_2" / p, read(prev / "attempt_1" / p))
            advice(shadow, case, 3)
            nf = shadow / "generation_3/diagnostics.json"
            notes = read(nf) if nf.exists() else {}
            if mode == "old":
                codes = path_notes(
                    statements(read(prev / "attempt_1/normalization.json")["normalized"]), case
                )
                notes = {k: v for k, v in notes.items() if k not in codes}
            note = (
                "\nRepair diagnostics for the last failed circuit:\n" + "\n".join(notes.values())
                if notes
                else ""
            )
            second.update(attempt=2, feedback=redact(ev["detail"] or ""))
            history = [first, second]
            save(shadow / "history.json", history)
            last = read(prev / "generation_1/request.json")
            req = deepcopy(last)
            req["seed"] += 1
            if a == "feedback":
                msg = read(prev / "generation_1/response.json")["choices"][0]["message"]
                req["messages"] += [dict(role="assistant", content=msg["content"]), feedback_message(ev)]
            else:
                try:
                    decode(src, case, history, req, None)
                except RequestCaptured:
                    pass
            req["messages"][-1]["content"] += note
            save(shadow / "sent_notes.json", notes)
            save(shadow / "expected.json", req)
    save(root / "ready.json", dict(ok=True))


def decode(src, case, h, req, text):
    plan = read(src / "plan.json")
    expert = EXPERTS[plan["circuit_type"]]()
    expert.set_targets(public_target(case))
    netlist_engine.component_bindings = bindings_for
    eng = netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
    eng.client = ArchiveClient()
    eng.client.response = text
    try:
        return generate(eng, expert, plan, src, "full", req["seed"] - 2, h)
    except RequestCaptured:
        assert eng.client.request["seed"] == req["seed"]
        req["messages"] = eng.client.request["messages"]
        raise


def run():
    assert read(root / "ready.json")["ok"]
    cases = read(root / "design.json")["cases"]
    rows = []
    bills = []
    for i, q in enumerate(cases):
        t = q["task"]
        a = q["arm"]
        case = CASES[t]
        src = SRC / t / a
        for mode in ["old", "new"] if i % 2 else ["new", "old"]:
            assert not (R7 / "STOP").exists()
            shadow = root / "inputs" / mode / t / a
            req = read(shadow / "expected.json")
            h = read(shadow / "history.json")
            meter = Timed(root / mode, [t], [a], True)
            meter.cap = 1
            f = root / mode / t / a
            resp = meter.call(t, a, "generation", req["messages"], req["seed"])
            assert read(f / "generation_1/request.json") == req
            work = f / "attempt_1"
            text = resp.choices[0].message.content
            try:
                if a == "feedback":
                    work.mkdir()
                    deck, _ = export(text, [], work)
                else:
                    deck = decode(src, case, h, req, text)
            except (ValueError, TypeError, KeyError, AttributeError):
                deck = None
            ev = score2(deck, case, work) if deck else dict(passed=False)
            h.append(dict(deck=deck, passed=ev["passed"]))
            save(f / "history.json", h)
            rec = result(t, a, h)
            rc = shadow / "generation_3/rc_advice.json"
            observed = ""
            if rc.exists():
                comp = rc_check(read(rc), f, 1)
                save(f / "comparison.json", comp)
                observed = comp["observed"]
            rows.append(
                dict(
                    t=t,
                    arm=a,
                    mode=mode,
                    notes=" ".join(read(shadow / "sent_notes.json")),
                    measured=ev.get("measured"),
                    passed=ev["passed"],
                    filtered=rec["effective"] and not names(h),
                    rc=observed,
                    reason=(ev.get("detail") or "")[:180],
                )
            )
            print(rows[-1], flush=True)
    for mode in ["old", "new"]:
        tasks = sorted((root / mode).glob("eda_*"))
        for d in tasks:
            save(d / "meter.json", [read(x) for x in sorted(d.glob("*/generation_1/meter.json"))])
        bills.extend(
            dict(condition=mode, **b)
            for b in ledger(root / mode, dict(tasks=[d.name for d in tasks], cap=4))
        )
    table(root / "calls.csv", bills)
    table(root / "results.csv", rows)
    save(root / "report.json", stats(bills))


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare"]:
        prepare()
    if sys.argv[1:] == ["--live"]:
        run()
