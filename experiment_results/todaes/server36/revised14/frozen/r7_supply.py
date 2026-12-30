"""Offline only. Recheck literal rail conflicts and equivalent numeric supply names through KiCad."""

import json, re
from r7_run import R7, SRC, read, save, Catalog, CASES, assess, score2
from r7_audit import load
from r2_common import table
from r7_index import probe

OUT = R7 / "supply"


def replay(folder, task, dest, deck, cat):
    ev = score2(deck, CASES[task], dest)
    gate = assess(folder, dest, CASES[task], cat, dest / "core")
    save(dest / "binding_gate.json", gate)
    return dict(
        passed=ev["passed"],
        core=gate["core"],
        binding=gate["binding"],
        before_xml=gate["before"],
        after_xml=gate["after"],
        detail=(ev.get("detail") or "")[:140],
    )


def fixture_variant(text, levels):
    # Only for observed simple symmetric or positive supply pairs. Keep all signal nets and RC values.
    assert len(levels) in (1, 2) and levels[-1] > 0
    high = levels[-1]
    low = levels[0] if len(levels) == 2 else None
    assert low is None or low == -high
    text, n = re.subn(r"(?im)^VCC VCC 0 DC [0-9.]+[ \t]*$", f"VCC VCC 0 DC {high:g}", text)
    assert n == 1
    if low is not None:
        if re.search(r"(?im)^VEE ", text):
            text, n = re.subn(r"(?im)^VEE VEE 0 DC -[0-9.]+[ \t]*$", f"VEE VEE 0 DC {low:g}", text)
            assert n == 1
        else:
            text, n = re.subn(r"(?im)^(X\S+ \S+ \S+ VCC) 0 (\S+ LM2904)$", r"\1 VEE \2", text)
            assert n == 1
            text = f"* Offline supply projection\nVEE VEE 0 DC {low:g}\n" + text
    return text


def run():
    OUT.mkdir()
    cat = Catalog()
    rows = []
    for r in load(R7 / "physical_v2/rails.csv"):
        if r["screen"] != "conflict":
            continue
        s, t, a = r["stage"], r["t"], r["arm"]
        f = (SRC if s == "R6b" else R7 / s / a) / t / a
        n = read(f / "result.json")["generations"]
        src = f / f"attempt_{n}"
        old = read(src / "normalization.json")["normalized"]
        levels = json.loads(r["explicit"])
        candidate = fixture_variant(old, levels)
        dest = OUT / s / t / a
        prompt = read(f / "generation_1/request.json")["messages"][0]["content"]
        rows.append(
            dict(
                stage=s,
                t=t,
                arm=a,
                probe="offline supply and rail connection",
                original=read(src / "score.json").get("measured"),
                template_9V="VCC VCC 0 DC 9" in prompt,
                levels=levels,
                **replay(f, t, dest, candidate, cat),
            )
        )
    for r in load(R7 / "checks/failures.csv"):
        if r["diagnosis"] != "numeric supply port":
            continue
        s, t, a = r["stage"], r["t"], r["mode"]
        f = R7 / s / a / t / a
        dest = OUT / s / t / a
        old = read(f / "history.json")[-1]["deck"]
        candidate = probe(old, CASES[t])
        assert candidate
        rows.append(
            dict(
                stage=s,
                t=t,
                arm=a,
                probe="equivalent alias only",
                original=read(f / "attempt_3/score.json").get("measured"),
                template_9V=False,
                levels=[],
                **replay(f, t, dest, candidate, cat),
            )
        )
    table(OUT / "offline.csv", rows)
    print(len(rows), sum(r["core"] for r in rows))


if __name__ == "__main__":
    run()
