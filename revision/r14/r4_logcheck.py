"""Check the post-run JSON comment parser without resampling or replacing any response."""

import json
from r4_loop import R4, check, read, response, save


def main():
    actual = []
    for file in sorted((R4 / "paired").glob("*/*/generation_*/advice.json")):
        src = file.parent.parent
        n = int(file.parent.name.split("_")[-1])
        plan = read(file)["plan"]
        current = check(plan, src / f"attempt_{n}", response(src, n))
        assert current == read(file.parent / "comparison.json")
        actual.append(str(file.relative_to(R4)))
    assert len(actual) == 2
    folder = R4 / "paired/eda_007/full"
    plan = read(folder / "generation_2/advice.json")["plan"]
    outcomes = []
    for n, marker, reason, issue in [
        (2, "ACCEPT", "", False),
        (1, "REJECT", "headroom", False),
        (1, "CONFLICT", "wiring", False),
        (1, "ACCEPT", "", True),
        (2, "REJECT", "bias", True),
    ]:
        raw = json.dumps(
            dict(instances=[], python=f"circuit = Circuit('example')\n# SIZE {marker} {reason}\n")
        )
        result = check(plan, folder / f"attempt_{n}", raw)
        assert result["declared"] == marker and result["reason"].strip() == reason
        assert bool(result["conflict"]) == issue
        outcomes.append(
            dict(
                test_marker=marker,
                source_attempt=n,
                observed=result["observed"],
                conflict=result["conflict"],
            )
        )
    save(R4 / "logcheck.json", dict(unchanged_comparisons=actual, synthetic_json_declarations=outcomes))


if __name__ == "__main__":
    main()
