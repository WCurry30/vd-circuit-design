"""Post-pilot sensitivity only. Simulate suggested values, never replace scored outputs."""

import json
import re

from r2_common import (
    CASES,
    _spice_number,
    parse,
    read,
    redact,
    score2,
    statements,
    table,
)
from r3_paired import cells
from r3_symbols import R3


def adopted():
    rows = []
    t = "eda_007"
    for s in sorted((R3 / "paired" / t).glob("*/attempt_*/sizing.json")):
        arm = s.parents[1].name
        src = s.parent
        n = int(src.name[-1])
        data = read(s)
        feedback = data["extra"]
        msg = read(src.parent / f"generation_{n + 1}/request.json")["messages"]
        assert feedback and feedback in msg[-1]["content"]
        text = read(src / "normalization.json")["normalized"]
        r = data["events"][0]["result"]["resistors_ohms"]
        actual = read(src.parent / f"attempt_{n + 1}/normalization.json")["normalized"]

        def values(deck):
            return {row[0]: _spice_number(row[3]) for row in statements(deck) if row[0].startswith("R")}

        proposed = {}
        v = values(actual)
        for role, ref in data["refs"].items():
            proposed[ref] = float(format(r[role], ".6g"))
            text, count = re.subn(
                r"(?im)^([ \t]*" + re.escape(ref) + r"[ \t]+\S+[ \t]+\S+[ \t]+)\S+",
                lambda m: m[1] + format(r[role], ".6g"),
                text,
            )
            assert count == 1
        d = R3 / "adoption" / arm
        ev = score2(text, CASES[t], d)
        rows.append(
            dict(
                arm=arm,
                attempt=n,
                gain=data["measured"],
                proposed=json.dumps(proposed),
                next_values=json.dumps(v),
                within_5pct=sum(abs(v.get(k, 0) / x - 1) <= 0.05 for k, x in proposed.items()),
                next_gain=read(src.parent / f"attempt_{n + 1}/score.json")["measured"],
                offline_gain=ev["measured"],
                offline_joint=ev["passed"],
            )
        )
    table(R3 / "adoption.csv", rows)
    print(rows)


def units():
    records = []
    for p in sorted((R3 / "paired").glob("*/reuse/attempt_*/instances.json")):
        t = p.parents[2].name
        src = p.parents[1]
        n = int(p.parent.name[-1])
        work = R3 / "units" / t / p.parent.name
        h = read(src / "history.json")[n - 1]
        items = read(p)
        selected = read(src / "selection.json")
        converted = 0
        reason = ""
        passed = None
        measured = None
        for item in items:
            args = item["args"]
            for k in [-2, -1]:
                if isinstance(args[k], str) and re.fullmatch(
                    r"(?i)(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+|meg|[kmunp])?", args[k]
                ):
                    args[k] = _spice_number(args[k])
                    converted += 1
        if converted:
            obj = parse(read(src / f"generation_{n}/response.json")["choices"][0]["message"]["content"])
            obj["instances"] = items
            try:
                text, events = cells(json.dumps(obj), selected, work)
            except ValueError as exc:
                reason = redact(str(exc))[:480]
            else:
                ev = score2(text, CASES[t], work)
                passed = ev["passed"]
                measured = ev.get("measured")
                reason = ev.get("detail", "")[:240] if not passed else ""
        records.append(
            dict(
                task=t,
                attempt=n,
                declared=len(items),
                called=len(h["events"]),
                converted=converted,
                offline_joint=passed,
                measured=measured,
                reason=reason,
                duplicate_ports=any(len(set(v["args"][2:-2])) != len(v["args"][2:-2]) for v in items),
            )
        )
    table(R3 / "cell_trace.csv", records)


if __name__ == "__main__":
    adopted()
    units()
