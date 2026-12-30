"""Offline evidence for R1.2. Screen original flags against the same sanitized deck as R14."""

from run19 import ROOT,OUT,CASES,read,sys
from run17 import frozen
from shared_spice_evaluator import _sanitize_deck
from r9_summary import write
import sqlite3, json

assert frozen() == 229
base = ROOT / sys.argv[1]
assert (base/"replay.sqlite").is_file() and not (base/"terminal_summary.csv").exists()
db = sqlite3.connect((base / "replay.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
rows = []
summary = []
for r in db.execute(
    """select t.*,a.deck,a.contract,a.device_rows,a.structure,a.interface from trials t left join attempts a on t.trial_id=a.trial_id and t.generation=a.n where t.raw=0"""
):
    w = OUT / r["evidence"] / f"attempt_{r['generation']}"
    normal = w / "normalization.json"
    joint = w / "evaluation/joint_evaluation.json"
    lines = []
    usable = 0
    reason = ""
    if normal.exists():
        try:
            text = _sanitize_deck(read(normal)["normalized"])
        except ValueError as e:
            reason = str(e)[:90]
        else:
            lines = [
                x.strip().upper()
                for x in text.splitlines()
                if x.strip() and not x.strip().startswith(("*", ".", "+"))
            ]
            usable = 1
    bad = json.loads(r["device_rows"] or "[]")
    survived = [x for x in bad if x.strip() in lines]
    port = []
    symbol = []
    prose = []
    polarity = []
    short = []
    other = []
    for line in survived:
        f = line.split()
        prefix = f[0][0]
        if prefix == "X" and len(f) < 7:
            port.append(line)
        elif prefix == "Q" and len(f) >= 5 and f[4].startswith("Q_NPN_"):
            symbol.append(line)
        elif prefix == "D" and ":" in line and "=" in line:
            prose.append(line)
        else:
            other.append(line)
    for line in lines:
        f = line.split()
        if (
            f[0].startswith("D")
            and len(f) >= 4
            and f[3] == "1N4733A"
            and f[2] == "0"
            and f[1] != "0"
            and CASES[r["t"]]["topology"].endswith("zener")
        ):
            polarity.append(line)
        if f[0].startswith("X") and len(f) >= 7 and f[6] == "LM2904" and f[1] == f[2]:
            short.append(line)
    found = dict(
        short_model_call=port,
        symbol_as_model=symbol,
        other_flag=other,
        prose=prose,
        zener_cathode_grounded=polarity,
        opamp_inputs_same_node=short,
    )
    rows.append(
        dict(
            trial_id=r["trial_id"],
            pop=r["pop"],
            model=r["model"],
            arm=r["arm"],
            deck=int(bool(r["deck"])),
            screenable=usable,
            joint=int(joint.is_file()),
            original_flag=int(r["contract"] or 0),
            removed_by_sanitizer=int(bool(bad and not survived) and usable),
            structure=r["structure"] or 0,
            interface=r["interface"] or 0,
            **{k: int(bool(v)) for k, v in found.items()},
            raw_flags=r["device_rows"] or "[]",
            evidence=json.dumps(found, ensure_ascii=False),
            reason=reason,
        )
    )
for pop, model, arm in dict.fromkeys((r["pop"], r["model"], r["arm"]) for r in rows):
    g = [r for r in rows if (r["pop"], r["model"], r["arm"]) == (pop, model, arm)]
    summary.append(
        dict(
            pop=pop,
            model=model,
            arm=arm,
            failed=len(g),
            **{k: sum(r[k] for r in g) for k in rows[0] if isinstance(rows[0][k], int)},
        )
    )
db.close()
write(base / "terminal_audit.csv", rows)
write(base / "terminal_summary.csv", summary)
