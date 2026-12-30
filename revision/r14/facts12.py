"""AC adapter: preserve execution failure, structure, terminal, DC and numerical feedback only."""

import re
from r2_common import read, redact
from comparison_inputs import feedback_message


def standard_feedback(work, ev):
    jf = work / "evaluation/joint_evaluation.json"
    if jf.exists():
        j = read(jf)
        assert not j["passed"]
        lines = [k + ": required topology not found" for k, v in j["structure"].items() if not v]
        for i, row in enumerate(j["numerical"]["checks"], 1):
            r = row["result"]
            if not r["passed"]:
                lines.append(f"condition {i}: " + (r["detail"] or r["failure_stage"] or "acceptance failed"))
        for x in j["operating_point"]:
            if not x["passed"]:
                lines.append(
                    f"condition {x['condition']}: forward-active OP requires reliable Vc > Vb > Ve for every NPN."
                )
        for text in j["topology_diagnostics"]:
            if re.match(
                r"^condition \d+: \S+ DC: |^\S+(?: (?:op-amp|LED|Zener))?(?: actual)? terminals: |^\S+ connects positive=",
                text,
            ):
                lines.append(text.split(". ", 1)[0].rstrip(".") + ".")
            elif text.startswith("No top-level voltage source connects "):
                lines.append(text.split(". ", 1)[0] + ".")
        detail = "\n".join(lines)[:3000]
    else:
        wire = read(work / "normalization.json")["wiring"]
        detail = (ev.get("detail") or "").removeprefix(redact("\n".join(wire) + "\n"))
    return feedback_message(dict(ev, detail=redact(detail)))["content"]


def expected(d, n):
    prev = read(d / "history.json")[n - 2]
    w = d / f"attempt_{n - 1}"
    assert not prev["passed"]
    msg = standard_feedback(w, read(w / "score.json")) if prev["deck"] else prev["feedback"]
    if (d / "selection.json").exists() and read(d / "selection.json"):
        msg = (
            msg.replace("in one Python code block", "inside the python field")
            + " Return the complete instances and python JSON object."
        )
    return msg


if __name__ == "__main__":
    from r8_run import OUT, save
    from r9_summary import load, write

    base = OUT / "revised11"
    root = OUT / "revised12"
    sel = {}
    logs = []
    for r in load(base / "unified/trials.csv"):
        if r["arm"] not in ("feedback", "reuse"):
            continue
        tid = r["trial_id"]
        d = base / tid
        for n in range(2, int(r["generations"]) + 1):
            msg = read(d / f"generation_{n}/request.json")["messages"][-1]["content"]
            new = expected(d, n)
            logs.append(dict(trial_id=tid, n=n, changed=int(new != msg), old=msg, new=new))
            if new != msg:
                sel.setdefault(tid, dict(start=n, branch="ac"))
    write(root / "screen_ac.csv", logs)
    save(root / "ac_selection.json", sel)
    print(len(logs), len(sel), sum(4 - x["start"] for x in sel.values()))
