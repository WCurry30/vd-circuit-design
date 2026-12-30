"""Check anonymized joins, denominators, file boundaries, and reproduced held-out tables."""
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from analyze_replication import ROOT, RESULTS, rows, tables

repo = RESULTS.parent
final = RESULTS / "final"
combined = final / "combined"
trials = rows(combined / "trials.csv")
assert len(trials) == len({x["trial_id"] for x in trials}) == 2880
arms = Counter(x["arm"] for x in trials)
assert sorted(arms.values()) == [60]*6 + [360]*7
assert len(rows(combined / "planning.csv")) == 1200
assert sum(x["arm"] in ("full", "pure") for x in rows(combined / "delivery.csv")) == 720
assert len(rows(final / "paper_data/held_trials.csv")) == 100
assert len(rows(final / "analog/upstream_scope.csv")) == 300
reply = set()
with gzip.open(combined / "records.jsonl.gz","rt",encoding="utf8") as stream:
    for line in stream:
        record = json.loads(line)
        assert set(record) == {"reply","request","model","answer","finish"}
        assert record["reply"] not in reply
        reply.add(record["reply"])
assert len(reply) == 9736
assert {x["response_id"] for name in ("calls.csv","aux_calls.csv") for x in rows(combined/name)} == reply
r22 = RESULTS / "todaes/server36/revised22"
assert len(rows(r22/"trials.csv")) == 60 and len(rows(r22/"calls.csv")) == 209
for name, records in tables().items():
    assert rows(ROOT/(name+".csv")) == [{key:str(value) for key,value in row.items()} for row in records], name
terminal = rows(ROOT/"terminal_diagnostics.csv")
assert len(terminal) == len({(x["repeat"],x["arm"],x["task"]) for x in terminal}) == 150
private = re.compile(rb"/(?:home|Users)/[a-zA-Z0-9_-]{2,}/|\.quarantine_[0-9]+|sk-[A-Za-z0-9_-]{24,}|chatcmpl-[A-Za-z0-9_-]{10,}|(?i:bearer [a-z0-9]{20,})")
for path in repo.rglob("*"):
    if ".git" in path.parts or "__pycache__" in path.parts:
        continue
    if path.is_symlink():
        assert path.exists() and repo in path.resolve().parents, path
    if not path.is_file():
        continue
    assert path.stat().st_size < 100_000_000 and path.name != ".env", path
    if path.suffix == ".py":
        compile(path.read_bytes(),str(path),"exec")
    if path.suffix == ".gz" or path.name.endswith(".gz.aa"):
        with gzip.open(path) as stream:
            previous = b""
            while block := stream.read(1024*1024):
                chunk = previous + block
                if path.name.endswith(".gz.aa"):
                    chunk = re.sub(rb"https?://[a-zA-Z0-9.-]+/home/", b"https://domain/", chunk)
                assert not private.search(chunk), path
                previous = block[-100:]
    else:
        assert not private.search(path.read_bytes()), path
print("Verified 2,520 main and 360 ablation trials, 9,736 responses, 720 delivery records,")
print("100 original held-out slots and 100 additional slots, 60 active-cell slots, joins and file checks.")
