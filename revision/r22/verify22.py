"""Offline, isolated rerun using only archived responses. No provider access."""

import csv
import json
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import study as s

root = s.HOME
assert __debug__
s.plan = s.verify_frozen()
assert len(s.positions) == 60
transport = [json.loads(x) for x in s.ledger.read_text().splitlines()]
requests = [x for x in transport if x["kind"] == "send"]
replies = [x for x in transport if x["kind"] == "reply"]
assert len(requests) <= 240 and len({x["i"] for x in requests}) == len(requests)
assert all(x["slot"] == requests[x["i"] - 1]["slot"] for x in replies)
assert len(set(x["slot"] for x in replies)) == len(replies)
active = set(s.cells.ACTIVE)


def trial(pos):
    k, t = pos
    folder = root / "live" / k / t
    data = s.read(folder / "result.json")
    h = s.read(folder / "history.json")
    checks = 0
    meter = s.Meter(k, t, True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        replay = s.history_at(Path(tmp), k, t, meter)
        f = Path(tmp) / k / t
        assert replay == data and s.read(f / "history.json") == h
        if (f / "selection.json").exists():
            assert s.read(f / "selection.json") == s.read(folder / "selection.json")
        for n, row in enumerate(h, 1):
            orig = folder / f"attempt_{n}"
            new = f / f"attempt_{n}"
            if row["deck"]:
                assert s.read(orig / "normalization.json") == s.read(
                    new / "normalization.json"
                )
                a, b = [s.read(g / "score.json") for g in (orig, new)]
                assert a["passed"] == b["passed"] == row["passed"]
                assert a.get("measured") == b.get("measured") and a.get(
                    "failure_stage"
                ) == b.get("failure_stage")
                files = [g / "evaluation/joint_evaluation.json" for g in (orig, new)]
                assert files[0].exists() == files[1].exists()
                if files[0].exists():
                    u, v = map(s.read, files)
                    assert (
                        u["structure"] == v["structure"]
                        and u["operating_point"] == v["operating_point"]
                    )

                    def observed(audit):
                        return [
                            tuple(
                                check["result"].get(name)
                                for name in (
                                    "metric",
                                    "target",
                                    "tolerance",
                                    "measured",
                                    "passed",
                                    "failure_stage",
                                )
                            )
                            for check in audit["numerical"]["checks"]
                        ]

                    assert observed(u) == observed(v)
                    checks += len(observed(u))
            if row["events"]:
                assert (
                    s.read(orig / "equivalent.json")["same"]
                    and s.read(new / "equivalent.json")["same"]
                )
                assert s.read(orig / "events.json") == row["events"]
    selected = (
        s.read(folder / "selection.json")
        if (folder / "selection.json").is_file()
        else []
    )
    assert len(h) <= 3 and not any(x["passed"] for x in h[:-1])
    assert len(h) == 3 or data["passed"] or data["error"] == "cell_selection_failed"
    items = [e["cell"] for row in h for e in row["events"]]
    final = [e["cell"] for e in h[-1]["events"]] if data["effective"] else []
    assert set(items) <= set(selected)
    logs = []
    ids = []
    for n in range(len(h) + 1):
        slot = "planning_1" if n == 0 else f"generation_{n}"
        reply = s.read(folder / slot / "response.json")
        u = reply["usage"]
        ids.append(reply["id"])
        assert reply["model"] == s.MODEL
        assert any(x["slot"] == f"{k}/{t}/{slot}" for x in replies)
        logs.append(
            dict(
                k=k,
                t=t,
                slot=slot,
                model=reply["model"],
                finish=reply["choices"][0]["finish_reason"],
                prompt=u["prompt_tokens"],
                completion=u["completion_tokens"],
                tokens=u["total_tokens"],
            )
        )
    row = dict(
        k=k,
        t=t,
        seed=s.seed(k, t),
        measurement_checks=checks,
        selection_failure=int(not h),
        selected=" ".join(selected),
        expanded=" ".join(items),
        accepted_cells=" ".join(final),
        selected_active=int(bool(active.intersection(selected))),
        expanded_active=int(bool(active.intersection(items))),
        accepted_active=int(bool(active.intersection(final))),
        instances=len(items),
        active_instances=sum(c in active for c in items),
        generation=len(h),
        first=int(bool(h and h[0]["passed"])),
        raw=int(data["passed"]),
        effective=int(data["effective"]),
        execution_feedback=sum(not x["deck"] for x in h[:-1]),
        circuit_feedback=sum(bool(x["deck"]) for x in h[:-1]),
        prep_tokens=logs[0]["tokens"],
        tokens=sum(x["tokens"] for x in logs),
    )
    return row, logs, ids


with ThreadPoolExecutor(max_workers=4) as pool:
    done = list(pool.map(trial, s.positions))
records = [x for x, _, _ in done]
logs = [i for _, g, _ in done for i in g]
ids = [i for _, _, g in done for i in g]
assert (
    len(ids)
    == len(set(ids))
    == len(logs)
    == len(replies)
    == len(list((root / "live").glob("*/*/*/response.json")))
)
assert sum(x["generation"] for x in records) + 60 == len(logs)
for name, g in [("trials", records), ("calls", logs)]:
    with (root / (name + ".csv")).open("x", encoding="utf-8-sig", newline="") as out:
        w = csv.DictWriter(out, fieldnames=list(g[0]))
        w.writeheader()
        w.writerows(sorted(g, key=lambda r: (r["k"], r["t"], r.get("slot", ""))))
summary = {
    k: sum(x[k] for x in records)
    for k, v in records[0].items()
    if isinstance(v, int) and k != "seed"
}
summary.update(
    positions=len(records),
    http=len(requests),
    responses=len(logs),
    selection_calls=60,
    selected_any=sum(bool(x["selected"]) for x in records),
    expanded_any=sum(bool(x["expanded"]) for x in records),
    accepted_any=sum(bool(x["accepted_cells"]) for x in records),
    replayed=len(done),
    finish_reasons=dict(Counter(x["finish"] for x in logs)),
)
s.save(root / "verified.json", summary)
print(summary)
