"""Isolate PySpice execution while honoring the public import promise."""

from run16 import ROOT, LAST, CASES, frozen, read, save
from archive import FINAL
from r4_adapter import export, PRELUDE
from r2_common import score2, redact
from r9_summary import load, write
from generation_adapters import _extract_code, _run_pyspice_export
from collections import defaultdict

assert frozen() == 229
dest = ROOT / "bridge_imports"
dest.mkdir()
rows = []
pairs = []
old = defaultdict(list)
for r in load(LAST / "legacy/attempts.csv"):
    m, k, t, a = r["trial"].split("/")
    if m == "v4" and a == "spicepilot":
        old[k, t].append(r)
assert len(old) == 60
for (k, t), g in old.items():
    for pop in ["revision"]:
        before = []
        after = []
        for j in range(1, 4):
            if pop == "submission":
                if j > len(g):
                    break
                r = g[j - 1]
                assert int(r["n"]) == j
                slot = FINAL / r["source"] / f"calls/call_{j:02}"
                original = r["deck"] or None
                initial = int(r["rescored"])
            else:
                d = ROOT / "baselines" / k / t / "spicepilot"
                h = read(d / "history.json")
                if j > len(h):
                    break
                slot = d / f"generation_{j}"
                original = h[j - 1]["deck"]
                initial = int(h[j - 1]["passed"])
            resp = read(slot / "response.json")
            text = resp["choices"][0]["message"]["content"]
            err = ""
            alt = None
            ok = 0
            work = dest / pop / k / t / str(j)
            work.mkdir(parents=True)
            try:
                if pop == "submission":
                    alt = export(text, [], work)[0]
                else:
                    src, error = _run_pyspice_export(
                        PRELUDE + _extract_code(text, "(?:python|pyspice)"),
                        work / "sandbox",
                        timeout_seconds=90,
                    )
                    if error:
                        if "bwrap:" in error or "sandbox execution failed" in error:
                            raise RuntimeError("sandbox unavailable")
                        raise ValueError(error)
                    alt = src.read_text()
            except (ValueError, KeyError, TypeError) as exc:
                err = redact(str(exc))[:240]
            if alt is not None:
                ok = int(score2(alt, CASES[t], work)["passed"])
            rows.append(
                dict(
                    pop=pop,
                    k=k,
                    t=t,
                    n=j,
                    source=str(slot.relative_to(FINAL.parent)),
                    response_id=resp["id"],
                    before=initial,
                    after=ok,
                    before_export=int(bool(original)),
                    after_export=int(bool(alt)),
                    identical=int(original == alt),
                    error=err,
                    deck=alt,
                )
            )
            before.append(initial)
            after.append(ok)
        pairs.append(
            dict(
                pop=pop,
                k=k,
                t=t,
                n=len(before),
                before=max(before),
                after=max(after),
                unobserved_tail=int(len(after) < 3 and not max(after)),
            )
        )
assert len(rows) == 155 and len(pairs) == 60
write(dest / "attempts.csv", rows)
write(dest / "pairs.csv", pairs)
summary = []
for pop in ["revision"]:
    a = [r for r in rows if r["pop"] == pop]
    b = [r for r in pairs if r["pop"] == pop]
    assert len(b) == 60
    summary.append(
        dict(
            source=pop,
            answers=len(a),
            **{key: sum(r[key] for r in a) for key in ["before_export", "after_export", "identical"]},
            **{key: sum(r[key] for r in b) for key in ["before", "after", "unobserved_tail"]},
            gain=sum(r["after"] > r["before"] for r in b),
            loss=sum(r["after"] < r["before"] for r in b),
        )
    )
save(dest / "summary.json", summary)
print(summary)
