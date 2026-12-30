"""Portable sidecar. Keep original R16 archive immutable; join on response_id."""

import csv, json, re
from pathlib import Path

root = Path(__file__).resolve().parents[2] / "experiment_results/todaes/revised16"


def read(f):
    return json.loads(f.read_text())


def rows(f):
    with f.open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


base = root / "bridge"
aligned = root / "bridge_imports"
records = []
simple = []
for pop, d in [("submission", base), ("revision", aligned)]:
    table = [r for r in rows(d / "attempts.csv") if r["pop"] == pop]
    for row in table:
        tag = row["response_id"]
        slot = root.parents[1] / row["source"]
        r = read(slot / "response.json")
        assert r["id"] == tag
        work = d / pop / row["k"] / row["t"] / row["n"]
        score = read(work / "score.json") if (work / "score.json").exists() else {}
        assert int(row["after"]) == bool(score.get("passed"))
        records.append(dict(row=row, score=score, submission_answer=r if pop == "submission" else None))
    z = next(x for x in read(d / "summary.json") if x["source"] == pop)
    assert z["answers"] == len(table)
    simple.append(z)
raw = dict(
    summary=simple,
    records=records,
    negative_control=read(base / "summary.json")[1],
    note="Old prompt through R14 bridge. New prompt through original exporter plus the promised import prelude. Negative control omits imports and is incompatible with the new prompt. Historical answer payloads included. New answer IDs join R16 trace.",
)
text = json.dumps(raw, ensure_ascii=False, indent=2)
assert not re.search(r"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", text)
with (root / "spicepilot_replay.json").open("x") as f:
    f.write(text)
print(simple)
