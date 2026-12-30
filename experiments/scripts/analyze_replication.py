"""Audit frozen held-out responses and reproduce the descriptive tables offline."""
import csv
import gzip
import json
from collections import Counter
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "experiment_results"
ROOT = RESULTS / "todaes/server36/revised14/replication"
METHODS = ("full", "pure", "equal_call", "feedback", "reuse")
RUNS = (1, 2, 3)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def audit():
    first = read(ROOT / "first_protocol.json")["blocks"]["1"]
    additional = read(ROOT / "repeat_protocol.json")
    cases = read(ROOT.parent / "qualify/requirements.json")
    assert list(cases) == first["tasks"] == additional["tasks"] and len(cases) == 10
    assert first["limits"] == additional["limits"] and set(first["limits"]) == set(METHODS)
    assert first["model"] == additional["model"]
    assert set(Counter(c["topology"] for c in cases.values()).values()) == {2}
    seeds = [first["seeds"]] + [additional["seeds"][f"repeat{r}"] for r in (2, 3)]
    assert len({v for block in seeds for v in block.values()}) == 30
    with gzip.open(ROOT / "records.jsonl.gz", "rt", encoding="utf8") as stream:
        data = [json.loads(line) for line in stream]
    slots = {(x["repeat"], x["result"]["task"], x["result"]["arm"]): x for x in data}
    assert len(slots) == len(data) == 150
    baseline = {(x["t"], x["arm"]): x for x in rows(RESULTS / "final/paper_data/held_trials.csv")
                if x["pop"] == "transfer_first"}
    assert len(baseline) == 50
    replay = {(x["repeat"], x["task"], x["arm"]): x for x in read(ROOT / "verified.json")}
    assert set(replay) == set(slots)
    seen, trials, calls = set(), [], []
    for r in RUNS:
        for t, case in cases.items():
            base = seeds[r-1][t]
            prompt = None
            for arm in METHODS:
                key = r, t, arm
                row = slots[key]
                res, history = row["result"], row["history"]
                check = replay[key]
                assert check["attempts"] == len(history) == res["generations"]
                assert check["requests"] == len(row["calls"])
                assert check["effective"] == res["effective"]
                assert not any(h["passed"] for h in history[:-1])
                assert res["passed"] == bool(history and history[-1]["passed"])
                assert res["effective"] == (res["passed"] and not res["first_rename"] and not res["last_rename"])
                assert (len(history) == 3 or res["passed"] or res["error"]), key
                counts = Counter()
                for call in row["calls"]:
                    stage, request = call["stage"], call["request"]
                    assert stage in ("planning", "generation")
                    counts[stage] += 1
                    assert counts[stage] == call["ordinal"] <= first["limits"][arm][int(stage == "generation")]
                    offset = first["control_offset"][t] if arm == "equal_call" else 0
                    assert request["seed"] == base + offset + call["ordinal"] - 1
                    assert request["model"] == first["model"] and request["extra_body"]["enable_thinking"] is False
                    assert call["reply"] not in seen and call["answer"]
                    seen.add(call["reply"])
                    assert call["tokens"] == call["input"] + call["output"]
                    assert 0 <= call["cached"] <= call["input"]
                    if stage == "generation":
                        assert (request["temperature"], request["max_tokens"]) == (0.3, 3072)
                        if arm == "full" and counts[stage] == 1:
                            prompt = request["messages"]
                        if arm == "equal_call":
                            assert request["messages"] == prompt
                    calls.append(dict(repeat=r, task=t, arm=arm, seed=request["seed"],
                                      **{k: v for k, v in call.items() if k not in ("request", "answer")}))
                assert counts["generation"] == len(history)
                shared = [c for c in slots[r,t,"full"]["calls"] if c["stage"] == "planning"] if arm == "equal_call" else []
                billed = row["calls"] + shared
                totals = dict(first=int(bool(history and history[0]["passed"])), raw=int(res["passed"]),
                              effective=int(res["effective"]), planning=counts["planning"]+len(shared),
                              generation=len(history), tokens=sum(c["tokens"] for c in billed))
                if r == 1:
                    assert all(int(baseline[t,arm][k]) == v for k,v in totals.items()), key
                trials.append(dict(repeat=r, task=t, topology=case["topology"], arm=arm,
                                   **totals, preparation_error=res["error"] if not history else ""))
    return trials, calls


def tables():
    trials, calls = audit()
    summary, tasks = [], []
    for arm in METHODS:
        subset = [x for x in trials if x["arm"] == arm]
        passed = {(x["repeat"], x["task"]): x["effective"] for x in subset}
        frequency = Counter()
        for x in subset[:10]:
            values = [passed[r,x["task"]] for r in RUNS]
            frequency[sum(values)] += 1
            tasks.append(dict(arm=arm, topology=x["topology"], task=x["task"],
                              first=values[0], repeat2=values[1], repeat3=values[2], accepted=sum(values)))
        wins = [x for x in subset if x["effective"]]
        coverage = {f"coverage_r{r}":len({x["topology"] for x in wins if x["repeat"] == r}) for r in RUNS}
        by_run = {f"passed_r{r}":sum(x["repeat"] == r for x in wins) for r in RUNS}
        summary.append(dict(arm=arm, **coverage, **{f"tasks_pass_{n}":frequency[n] for n in range(4)},
                            accepted=len(wins), n=len(subset), **by_run))
    return dict(trials=trials, usage=calls, per_task=tasks, paper_table=summary)


if __name__ == "__main__":
    for name, data in tables().items():
        with (ROOT / (name + ".csv")).open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(data[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        print(name, len(data))
