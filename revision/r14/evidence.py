from pathlib import Path
import sys
from collections import Counter
from probe import load, write


def main(base, out):
    out.mkdir()
    obs = load(base / "observations.csv")
    pairs = load(base / "pairs.csv")
    counts = load(base / "slices/passives.csv")
    seen = {}
    ar = []
    bins = []
    cross = []
    for x in obs:
        if int(x["duplicate"]):
            seen.setdefault(x["trial_id"], int(x["n"]))
    for group in ["both", "full_only", "feedback_only", "neither", "all"]:
        sub = [x for x in pairs if group == "all" or group == x["outcome"]]
        matched = [y for y in counts if y["has_plan"] == "1" and (group == "all" or group == y["outcome"])]
        assert all(x[key] in ("0", "1") for x in matched for key in x if key.endswith("_matches_RC"))
        hist = Counter((x["full_first"], x["ac_first"]) for x in sub)
        bins.append(
            dict(
                outcome=group,
                n=len(sub),
                plans=len(matched),
                both_first=hist["1", "1"],
                first_full=hist["1", "0"],
                first_feedback=hist["0", "1"],
                neither_first=hist["0", "0"],
                **{
                    a + "_" + b + "_RC_match": sum(int(x[a + "_" + b + "_matches_RC"]) for x in matched)
                    for a in ("full", "ac")
                    for b in ("first", "final")
                },
            )
        )
        for a in ("full", "ac"):
            repeat = Counter(seen.get(x[a + "_trial_id"]) for x in sub)
            assert repeat[2] + repeat[3] == sum(int(x[a + "_early_repeat"]) for x in sub)
            ar.append(
                dict(
                    outcome=group,
                    arm=a,
                    n=len(sub),
                    first=sum(int(x[a + "_first"]) for x in sub),
                    generation_calls=sum(int(x[a + "_n"]) for x in sub),
                    stopped_before_generation=sum(x[a + "_n"] == "0" for x in sub),
                    first_repeat_at_second=repeat[2],
                    first_repeat_at_third=repeat[3],
                    no_consecutive_repeat=repeat[None],
                )
            )
    for x in pairs:
        if x["outcome"] not in ("full_only", "feedback_only"):
            continue
        loss = "ac" if x["outcome"] == "full_only" else "full"
        cross.append(
            dict(
                task=x["task"],
                repeat=x["repeat"],
                outcome=x["outcome"],
                loss=x[loss + "_final_category"],
                full_n=x["full_n"],
                feedback_n=x["ac_n"],
                first_repeat=seen.get(x[loss + "_trial_id"]),
                detail=x[loss + "_last_detail"],
            )
        )
    assert len(cross) == 19
    for key, table in [("stalls", ar), ("match", bins), ("discordant", cross)]:
        write(out / (key + ".csv"), table)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
