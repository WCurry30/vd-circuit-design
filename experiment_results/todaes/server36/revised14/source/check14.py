from r8_run import OUT, CASES, read, save as save
from pathlib import Path
from r9_summary import load, write
from r2_common import score2
from shared_spice_evaluator import _sanitize_deck
from unified_benchmark import fixed_model_deck
import sys, re
from collections import Counter

ROOT = OUT / "revised14"
SRC = Path(__file__).resolve().parent
for mod in ["shared_spice_evaluator", "unified_benchmark", "netlist_engine", "benchmark_structure"]:
    assert Path(sys.modules[mod].__file__).resolve().parent == SRC / "development", mod


def frozen():
    files = [x for x in (ROOT / "frozen").rglob("*") if x.is_file()]
    for x in files:
        assert x.read_bytes() == (SRC / x.relative_to(ROOT / "frozen")).read_bytes(), x
    assert len(files) > 145
    return len(files)


def duplicate(tid, n, passed, deck, answer):
    raw = Counter(
        z.split()[0].upper() for z in answer.splitlines() if z.strip() and not z.lstrip().startswith("*")
    )
    refs = [
        z.split()[0].upper()
        for z in (deck or "").splitlines()
        if z.strip() and z.split()[0][0].upper() in "RCLDMQXVI"
    ]
    repeated = {r for r, v in Counter(refs).items() if v > 1}
    for r in refs:
        base = re.sub(r"_DUP\d+$", "", r)
        if base != r and raw[base] > 1:
            repeated.add(base)
    if repeated:
        return dict(
            trial_id=tid,
            attempt=n,
            passed=int(passed),
            repeated=" ".join(sorted(repeated)),
            mos=int(any(x.startswith("M") for x in repeated)),
            action="exclude ambiguous success in separate sensitivity" if passed else "already failed",
        )


def verify():
    assert (
        _sanitize_deck("* t\n.PrObE v(OUT)\n+ v(b)\nR1 IN X 1k\n+ TC=1\n.END") == "* t\nR1 IN X 1k\n+ TC=1\n"
    )
    assert ".probeX" in _sanitize_deck(".probeX")
    fixed_model_deck("* OK\nR1 IN X 1k\nR10 X 0 2k\n.end")
    for kind in "RCLDMQXVI":
        try:
            fixed_model_deck(f"* x\n{kind}1 x y 1\n{kind.lower()}1 a b 2")
        except ValueError as e:
            assert "duplicate instance" in str(e)
        else:
            raise AssertionError(kind)
    out = ROOT / "checks"
    out.mkdir()
    rows = []
    dupl = load(OUT / "revised13/checks/duplicates.csv") + read(OUT / "revised13/held_audit/duplicates.json")
    probe = {
        (r["trial_id"], int(r["attempt"])): int(r["after"])
        for r in load(OUT / "revised13/probe_only/pairs.csv")
    }
    repeat = {(r["trial_id"], int(r["attempt"])) for r in dupl}
    for v in [12, 13]:
        src = OUT / f"revised{v}"
        cases = CASES if v == 12 else read(src / "qualify/requirements.json")
        trials = {r["trial_id"]: r for r in load(src / "unified/trials.csv")}
        for a in load(src / "unified/attempts.csv"):
            if not a["netlist"]:
                continue
            tid = a["trial_id"]
            n = int(a["attempt"])
            key = (tid, n)
            t = trials[tid]
            text = a["netlist"]
            old = int(a["passed"])
            case = cases[t["task"]]
            if key in repeat:
                for ref in next(r for r in dupl if (r["trial_id"], int(r["attempt"])) == key)[
                    "repeated"
                ].split():
                    text = re.sub(r"(?im)^([ \t]*" + re.escape(ref) + r")_DUP\d+\b", r"\1", text)
            dest = out / "decks" / tid / str(n)
            ev = score2(text, case, dest)
            new = int(ev["passed"])
            detail = ev.get("detail") or ""
            if key in repeat:
                assert "duplicate instance" in detail, (key, detail)
            assert new == (0 if key in repeat else probe.get(key, old)), (key, detail)
            rows.append(
                dict(
                    version=v,
                    trial_id=tid,
                    arm=t["arm"],
                    attempt=n,
                    last=int(n == int(t["generations"])),
                    probe=int(key in probe),
                    duplicate=int(key in repeat),
                    before=old,
                    after=new,
                    affected=int(key in repeat or key in probe),
                    detail=detail[:100],
                )
            )
    write(out / "replay.csv", rows)
    assert (
        len(rows) == 717 and sum(x["duplicate"] for x in rows) == 11 and sum(x["probe"] for x in rows) == 23
    )
    print(len(rows), sum(x["before"] != x["after"] for x in rows))


if __name__ == "__main__":
    verify()
