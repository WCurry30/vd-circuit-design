"""Negative controls plus independent frequency-response checks without task inputs."""

import math, subprocess
from upgrade import lowpass_template, loop_notes
from probe import rows, write, save, read
from r8_run import RequestFilter, OUT
from pathlib import Path
import ast

root = OUT / "revised10"


def tests():
    src = Path(__file__).with_name("upgrade.py").read_text()
    tree = ast.parse(src)
    assert not any(
        x in src.lower()
        for x in ("eda_", "hold9", "reference.cir", "score.json", "trial_id", "task_id", "case[", "checks[")
    )
    assert all(
        isinstance(x, ast.Import) and [v.name for v in x.names] == ["re"]
        for x in ast.walk(tree)
        if isinstance(x, (ast.Import, ast.ImportFrom))
    )
    fixture = "Vpos P 0 9\nVneg M 0 -9\nVin A 0 AC 1\n"
    trials = [
        ("follower", "X1 A Z P M Z LM2904", ""),
        ("divider", "X1 A B P M Z LM2904\nRf Z B 33k\nRg B 0 5k", ""),
        ("inverting", "X1 0 B P M Z LM2904\nRf B Z 17k\nRi A B 5k", ""),
        ("no_dc", "X1 A B P M Z LM2904\nCf Z B 1n\nRg B 0 9k", "open_loop"),
        ("clamped", "X1 A M P M Z LM2904", "clamp"),
        ("floating", "X1 B Z P M Z LM2904\nCa A B 2n", "isolated"),
        ("feedback_to_signal", "X1 B Z P M Z LM2904\nRa Z B 22k\nRb B 0 2k", "positive"),
        ("one_arm", "X1 A B P M Z LM2904\nRa Z B 22k", "stub"),
        ("rails", "X1 A Z Z M Z LM2904", "rail_short"),
        ("transistor_loop", "X1 A B P M Z LM2904\nQ1 P Z B model", ""),
        ("other_pins", "X1 A B P M Z UNKNOWN", ""),
        ("multiamp", "X1 A B P M Z LM2904\nX2 Z B P M B LM2904", ""),
    ]
    checks = []
    for title, text, expected in trials:
        rr = rows(fixture + text)
        for flip in (False, True):
            if flip:
                change = {n: "NODE_" + n for n in "ABPMZ"}
                for r in rr:
                    r[0] += "_ALT"
                    r[1:] = [change.get(x, x) for x in r[1:]]
                    if r[0][0] in "RC":
                        r[1:3] = r[1:3][::-1]
                rr.reverse()
            tags = loop_notes(rr, "linear voltage amplifier")
            assert set(tags) == ({expected} if expected else set()), (title, tags)
            assert not loop_notes(rr, "Schmitt comparator with buffer")
            checks.append(dict(name=title, renamed=flip, expected=expected, observed=" ".join(tags)))
    write(root / "unit.csv", checks)
    parent = RequestFilter._template
    for topo in ["passive_rc", "buffered_rc", "inverting_active"]:
        assert parent(topo) == lowpass_template(topo, parent)
    d = root / "analytic"
    d.mkdir()
    table = []
    for f in (173, 819, 3720):
        for q in (0.5, 1 / math.sqrt(2), 1.1):
            for ratio in (1, 2.3):
                r1 = 6800
                r2 = r1 * ratio
                w = 2 * math.pi * f
                c2 = 1 / (q * w * (r1 + r2))
                c1 = 1 / (w * w * r1 * r2 * c2)
                for kind, text in [
                    ("before", parent("sallen_key")[0]),
                    ("after", lowpass_template("sallen_key", parent)[0]),
                ]:
                    lines = ["* small-signal check, ideal unity buffer"]
                    for line in text.splitlines():
                        x = line.split()
                        if x[0] == "X1":
                            line = f"Ebuf {x[5]} 0 {x[1]} 0 1"
                        if x[-1] == "<calculate>":
                            line = line.replace("<calculate>", str(dict(R1=r1, R2=r2, C1=c1, C2=c2)[x[0]]))
                        lines.append(line)
                    lines += [
                        ".control",
                        f"ac dec 1 {f / 10} {10 * f}",
                        "set numdgt=15",
                        "wrdata response.dat mag(v(out))",
                        ".endc",
                        ".end",
                    ]
                    path = d / str(len(table))
                    path.mkdir()
                    (path / "check.cir").write_text("\n".join(lines) + "\n")
                    subprocess.run(
                        ["ngspice", "-b", "-o", "log.txt", "check.cir"],
                        cwd=path,
                        stdout=subprocess.DEVNULL,
                        timeout=10,
                    )
                    vals = [
                        list(map(float, line.split()))
                        for line in (path / "response.dat").read_text().splitlines()
                    ]
                    assert len(vals) == 3
                    err = max(abs(y - 1 / math.hypot(1 - (x / f) ** 2, x / f / q)) for x, y in vals)
                    assert (err < 1e-6) == (kind == "after"), (kind, err)
                    table.append(
                        dict(
                            id=path.name,
                            version=kind,
                            f0=f,
                            Q=q,
                            ratio=ratio,
                            center=vals[1][1],
                            max_abs_error=err,
                        )
                    )
    write(root / "analytic.csv", table)
    sel = read(root / "selection.json")
    cap = sum(4 - x["start"] for x in sel.values())
    assert cap <= 70
    save(
        root / "policy.json",
        dict(
            source="revised9/main only",
            design="Exploratory, not held-out. All arms with changed prompt by selection.json. Same seeds, 3-generation cap, stop independently. Exact cache only. Template affects synthesis, not PySpice. Diagnostic shared across feedback arms. No planning changes. No target or score overrides.",
            live_limit=cap,
            gate="Compare against R9 on complete main grid. Inspect both changes separately. Prefer nondecreasing Full effective and all_strict with gain in at least one and <=10% increase in per-success CNY, no new interface failures or deterioration in baseline implementation. No inference to new families. Report both paired and per-family changes. No retuning on results.",
            new_generation_examples=0,
            new_families=0,
            changes=[
                "one existing low-pass family template with Q relation",
                "one DC graph diagnostic with six message types",
            ],
            hours=None,
        ),
    )
    print("ok", len(table), len(checks), len(sel), cap)


if __name__ == "__main__":
    tests()
