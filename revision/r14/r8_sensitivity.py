"""Post-hoc diagnostics on the locked sample. Never modify primary results."""

import sqlite3, sys
from pathlib import Path
from r8_summary import compare, write


def main(base, output):
    db = sqlite3.connect((base / "unified/replay.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = [
        dict(x)
        for x in db.execute(
            """SELECT repeat AS k,task AS t, arm, generations,effective,filtered,complete,core,strict,core*complete AS complete_core, strict*complete AS complete_strict,complete*effective AS complete_effective FROM trials JOIN delivery USING(trial_id,task,arm,repeat,effective) ORDER BY repeat, task, arm"""
        )
    ]
    assert len(rows) == 120
    both = {(x["k"], x["t"]) for x in rows if x["generations"] == 0}
    out = []
    for name, group in [
        ("all", rows),
        ("both_generated", [x for x in rows if (x["k"], x["t"]) not in both]),
    ]:
        for col in (
            "effective",
            "filtered",
            "complete_effective",
            "core",
            "strict",
            "complete_core",
            "complete_strict",
        ):
            count = {a: sum(r[col] for r in group if r["arm"] == a) for a in ["full", "pure"]}
            out.append(dict(sample=name, **count, **compare(group, col, "pure")))
    write(output, out)
    db.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
