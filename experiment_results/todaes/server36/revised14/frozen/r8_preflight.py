from r7_run import R7, SRC, CASES, read, save, score2
from r2_common import table
from r8_rules import port, rail_plan, constrain
from r7_filter import RequestFilter
from r6_names import equivalent
import sys

R8 = R7.parent / "revised8"


def main(dest):
    dest.mkdir()
    rows = []
    prompts = []
    case = next(c for c in CASES.values() if c["checks"][0]["nodes"]["input"] == "VCC")
    for line in [
        "V1 1 0 12\nV2 2 0 5",
        "V1 1 0 12\nR2 VCC 0 10",
        "V1 1 0 -5",
        "V1 1 0 0",
        "V1 1 0 9\nX1 N VCC 1 0 OUT LM2904",
        "V1 1 0 9\n+ AC 1",
    ]:
        assert not port(line + "\nR1 1 OUT 1\n", case)[1]
    for stage, root, pat in [("r6", SRC, "eda_*/*/history.json")] + [
        (k, R7 / k, "*/eda_*/*/history.json") for k in ["repeat1", "repeat2"]
    ]:
        for f in sorted(root.glob(pat)):
            d = f.parent
            t = d.parent.name
            arm = d.name
            case = CASES[t]
            if arm in ("pure", "full") and (d / "plan.json").is_file():
                plan = read(d / "plan.json")
                policy = rail_plan(plan, case["user_requirement"])
                old = read(d / "generation_1/request.json")["messages"][0]["content"]
                new = constrain(old, policy)
                prompts.append(dict(stage=stage, t=t, arm=arm, **policy, changed=new != old))
                if stage.startswith("repeat") and t == "eda_010" and arm == "full":
                    assert "VCC VCC 0 DC 15\nVEE VEE 0 DC -15" in new and "VCC VEE OUT LM2904" in new
            for i, h in enumerate(read(f), 1):
                if not h["deck"]:
                    continue
                old = read(d / f"attempt_{i}/score.json")
                folder = dest / stage / t / arm / str(i)
                new = score2(h["deck"], case, folder)
                meta = read(folder / "normalization.json")
                alias = meta["net_aliases"]
                if alias:
                    assert equivalent(h["deck"], meta["normalized"])[0] == alias
                else:
                    assert (new["passed"], new.get("measured")) == (old["passed"], old.get("measured"))
                assert not (old["passed"] and not new["passed"])
                rows.append(
                    dict(
                        stage=stage,
                        t=t,
                        arm=arm,
                        n=i,
                        old=old["passed"],
                        new=new["passed"],
                        nets=alias,
                        refs=meta["renamed"],
                    )
                )
    table(dest / "history.csv", rows)
    table(dest / "prompts.csv", prompts)
    assert {("eda_016", "pure"), ("eda_210", "full")} <= {
        (x["t"], x["arm"]) for x in rows if x["stage"] == "repeat2" and x["new"] and not x["old"]
    }
    for t, c in CASES.items():
        if c["topology"] == "sallen_key":
            prompt = RequestFilter().get_netlist_prompts(c["user_requirement"], "", 1, "", "")[0]
            new = constrain(prompt, rail_plan({"components": []}, c["user_requirement"]))
            assert "VEE VEE 0 DC -12" in new and "VCC VEE OUT LM2904" in new
    info = dict(
        decks=len(rows),
        aliases=sum(bool(r["nets"]) for r in rows),
        previous=sum(r["old"] for r in rows),
        passed=sum(r["new"] for r in rows),
        prompt_checks=len(prompts),
    )
    save(dest / "done.json", info)
    print(info)


if __name__ == "__main__":
    main(R8 / sys.argv[1])
