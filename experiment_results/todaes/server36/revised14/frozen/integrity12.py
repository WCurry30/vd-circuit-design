"""Sensitivity only. Never edit main decks, change outcomes, or initiate more generation."""

from collections import Counter
from r8_run import OUT, CASES, read
from r2_common import score2
from r9_summary import write, load, compare
import re

root = OUT / "revised12"
folder = root / "duplicate_probe"
folder.mkdir()
rows = []
bad = set()
trials = load(root / "unified/trials.csv")
for r in load(root / "evidence/duplicates.csv"):
    tid = r["trial_id"]
    n = r["attempt"]
    trial = root / tid
    orig = read(trial / f"generation_{n}/response.json")["choices"][0]["message"]["content"]
    names = Counter(
        x.split()[0].upper() for x in orig.splitlines() if x.strip() and not x.lstrip().startswith("*")
    )
    for ref in r["refs"].split():
        assert names[ref.rsplit("_DUP", 1)[0]] >= 2, (tid, ref)
    if r["passed"] == "0":
        continue
    bad.add(tid)
    deck = read(trial / f"attempt_{n}/normalization.json")["raw"]
    text = deck.splitlines()
    t = tid.split("/")[2]
    dups = {ref.rsplit("_DUP", 1)[0] for ref in r["refs"].split()}
    for policy in ["first", "last"]:
        keep = {}
        for i, line in enumerate(text):
            x = line.split()
            if x:
                ref = re.sub(r"_DUP\d+$", "", x[0].upper())
                if ref in dups:
                    keep.setdefault(ref, []).append(i)
        drop = {i for ids in keep.values() for i in (ids[1:] if policy == "first" else ids[:-1])}
        reduced = "\n".join(
            re.sub(r"^(\s*\S+)_DUP\d+\s", r"\1 ", line) for i, line in enumerate(text) if i not in drop
        )
        ev = score2(reduced, CASES[t], folder / tid / policy)
        rows.append(
            dict(
                trial_id=tid,
                attempt=n,
                policy=policy,
                original=read(trial / f"attempt_{n}/score.json")["measured"],
                measured=ev.get("measured"),
                passed=ev["passed"],
            )
        )
write(folder / "variants.csv", rows)
grid = [
    dict(k=x["repeat"], t=x["task"], arm=x["arm"], effective="0" if x["trial_id"] in bad else x["effective"])
    for x in trials
]
write(
    folder / "contrasts.csv",
    [compare(grid, "effective", a) for a in ("pure", "feedback", "reuse", "equal_call")],
)
print(rows)
