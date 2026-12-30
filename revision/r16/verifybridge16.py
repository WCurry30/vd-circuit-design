"""Offline joint check of the R15 SPICEPilot trial slice and R16 answer sidecar."""

import json, sqlite3, csv
from pathlib import Path

b = Path(__file__).resolve().parent
p = b.parent / "revised15"
data = json.loads((b / "spicepilot_replay.json").read_text())
db = sqlite3.connect((b / "combined/replay.sqlite").as_uri() + "?mode=ro", uri=True)
z = {
    r[0]: r[1:]
    for r in db.execute(
        "select c.response_id,a.passed,a.deck from attempts a join calls c using(trial_id) where a.trial_id like '%/spicepilot' and c.slot='generation_'||a.n"
    )
}
assert len(z) == 155
with (p / "legacy/attempts.csv").open(encoding="utf-8-sig") as f:
    old = {(r["trial"], r["n"]): r for r in csv.DictReader(f)}
for v in data["records"]:
    r = v["row"]
    rid = r["response_id"]
    assert bool(v["score"].get("passed")) == int(r["after"])
    if r["pop"] == "revision":
        assert z[rid] == (int(r["before"]), r["deck"] or None) and r["before"] == r["after"]
    else:
        w = old["v4/" + r["k"] + "/" + r["t"] + "/spicepilot", r["n"]]
        assert w["rescored"] == r["before"] and v["submission_answer"]["id"] == rid
for s in data["summary"]:
    rows = [v["row"] for v in data["records"] if v["row"]["pop"] == s["source"]]
    assert len(rows) == s["answers"]
    for key in ["before", "after"]:
        assert len({(r["t"], r["k"]) for r in rows if int(r[key])}) == s[key]
        assert sum(int(r[key + "_export"]) for r in rows) == s[key + "_export"]
db.close()
print(len(data["records"]), "verified", data["summary"])
