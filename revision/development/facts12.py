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


