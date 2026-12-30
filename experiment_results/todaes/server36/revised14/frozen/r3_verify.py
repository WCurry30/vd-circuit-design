"""Offline cross-check of all paid calls, replayed prefixes and scored paired attempts."""

from collections import Counter

from paired_stats import rows
from r2_common import CASES, ROOT, TASKS, read, save, score2, table
from r3_paired import LIMITS, Picker
from r3_symbols import R3, SignedCatalog
from r3_synthesis import result
from revised_catalog import covered


def verify():
    dest = R3 / "verification"
    dest.mkdir()
    calls = rows("revised3/calls.csv")
    ids = set()
    counts = Counter()
    by_key = {}
    for row in calls:
        path = R3 / row["path"]
        response = read(path / "response.json")
        request = read(path / "request.json")
        assert (
            response["id"] not in ids
            and response["model"] == request["model"] == "deepseek-ai/DeepSeek-V4-Flash"
        )
        ids.add(response["id"])
        counts[row["batch"]] += 1
        if row["batch"] == "paired":
            by_key[row["task"], row["arm"], row["stage"], int(row["ordinal"])] = read(
                path / "meter.json"
            )
    pairs = R3 / "paired"
    protocol = read(pairs / "protocol.json")
    meter = read(pairs / "meter.json")
    assert counts["paired"] == len(by_key) == len(meter) <= protocol["cap"]
    assert all(by_key[x["task"], x["arm"], x["stage"], x["ordinal"]] == x for x in meter)
    assert len(ids) == len(list(R3.glob("**/response.json"))) == len(list(R3.glob("**/request.json")))
    diffs = []
    verified = []
    for t in TASKS:
        req = [read(R3 / "prefix" / k / t / "full/generation_1/request.json") for k in ["k3", "k2"]]
        diffs.append(dict(task=t, identical_first_request=req[0] == req[1]))
        for a in LIMITS:
            src = pairs / t / a
            h = read(src / "history.json")
            old = read(src / "result.json")
            for item in h:
                n = item["attempt"]
                d = src / f"attempt_{n}"
                assert (t, a, "generation", n) in by_key
                if not item["deck"]:
                    assert not item["passed"] and not (d / "score.json").exists()
                    continue
                ev = score2(item["deck"], CASES[t], dest / t / a / d.name)
                prev = read(d / "score.json")
                assert ev["passed"] == prev["passed"] == item["passed"] and ev.get(
                    "measured"
                ) == prev.get("measured")
                verified.append(
                    dict(task=t, arm=a, n=n, passed=ev["passed"], measured=ev.get("measured"))
                )
            assert result(t, a, h, old["error"]) == old
    table(dest / "checks.csv", verified)
    table(dest / "prefix_requests.csv", diffs)
    # Sweep the post-pilot signed symbol fix on both candidate prefixes; do not overwrite pilot scores.
    catalog = SignedCatalog()
    delta = []
    total = 0
    picker = Picker("structured rail query", catalog)
    picker.search(
        ["power:+VCC", "power:-VEE", "power:GND", {"query": "Connector", "parameters": {"pin_count": 2}}]
    )
    _, _, bound = picker.bind(
        [
            dict(uid=k, option="Q" + str(i), lib_id=lib)
            for i, (k, lib) in enumerate(
                [("VCC", "VCC"), ("VEE", "VEE"), ("G1", "GND"), ("J1", "Conn_01x02")], 1
            )
        ]
    )
    assert all(not x["spice_reference"] for x in bound)
    for x in rows("revised3/choices.csv"):
        path = ROOT / x["archive"]
        obj = read(path.parent / "candidates.json")
        gold = read(path)["golden_components"]
        for k in ("3", "2"):
            choice = x["choice" + k]
            parts = []
            if choice:
                data = next(v["data"] for v in obj["candidates"] if v["index"] == int(choice))
                parts = [part for c in data["components"] if (part := catalog.lookup(c))]
            value = sum(covered(g, parts) for g in gold) / len(gold)
            total += 1
            if abs(value - float(x["recall" + k])) > 1e-10:
                delta.append(dict(task=x["task"], model=x["model"], k=k, old=x["recall" + k], new=value))
    assert total == 600
    save(
        dest / "report.json",
        dict(
            unique_responses=len(ids),
            batches=counts,
            paired_resimulations=len(verified),
            paired_results=16,
            identical_requests=diffs,
            signed_pure_bindings=bound,
            recall_pairs=total,
            recall_changes=delta,
        ),
    )
    print(len(ids), len(verified), len(delta))


if __name__ == "__main__":
    verify()
