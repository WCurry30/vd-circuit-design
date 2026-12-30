from run16 import (
    ROOT,
    BASE,
    DEV,
    PRO,
    CASES,
    read,
    save,
    frozen,
    install,
    cached,
    r8_cache,
    r6_run,
    sys,
    deepcopy,
)
from formal_protocol import generic_prompts
import r3_synthesis
from netlist_engine import NetlistEngine

MODES = ["no_preparation", "no_family_prompts", "no_cleanup"]


def setup():
    assert frozen() == 229 and len(CASES) == 20
    slots = []
    for k, p in PRO["blocks"].items():
        for m in MODES:
            (ROOT / m / k).mkdir(parents=True)
        for t in p["tasks"]:
            assert read(DEV / "main" / k / t / "full/result.json")["generations"] >= 1
            for mode in MODES:
                slots.append([mode, k, t])
    assert len(slots) == 180
    save(
        ROOT / "protocol.json",
        dict(
            r14_files=229,
            development=PRO,
            slots=slots,
            removals={
                MODES[
                    0
                ]: "No planner, BOM, retrieval or planner-derived rails. Keep original requirement, public inputs, family routing, feedback and sizing.",
                MODES[
                    1
                ]: "Replace get_netlist_prompts with the submitted formal_protocol.generic_prompts only. Keep repair tools and cleanup.",
                MODES[
                    2
                ]: "NetlistEngine.cleanup_enabled=False. Keep extraction, evaluator normalization and duplicate rejection.",
            },
            endpoints="Joint acceptance, no reference-only repair, additional interface sensitivity, observed costs, loss and discordance clustered on 20 tasks. No held-out data. Same seed and cap of three generation attempts. Stop at first joint success. No new planning responses. At most two transport retries per missing reply, no re-sampling.",
        ),
    )


def empty(meter, t, req, seed, folder, catalog):
    return {"elaborated_requirement": req, "components": []}, {}


old_generate = r3_synthesis.generate
old_plan = r6_run.plan_full


def generic(engine, expert, *args):
    expert.get_netlist_prompts = generic_prompts
    return old_generate(engine, expert, *args)


def run(m, k, t, verify):
    rel = f"{m}/{k}"
    base = ROOT / ("replay" if verify else ".") / rel
    base.mkdir(exist_ok=True, parents=True)
    d = base / t / "full"
    ref = DEV / "main" / k / t / "full"
    p = deepcopy(PRO["blocks"][k])
    p["orders"][t] = ["full"]
    p["origins"][t] = (
        [f"revised16/{rel}"]
        if verify
        else [
            f"revised14/patch12/main/{k}",
            f"revised14/rank_ablation/{k}",
            f"revised15/first/{k}",
            f"revised15/unbound/{k}",
        ]
        + [f"revised{i}/main/{k}" for i in [12, 11, 10, 9, 8]]
        + p["origins"][t]
    )
    r6_run.plan_full = empty if m == MODES[0] else old_plan
    r3_synthesis.generate = generic if m == MODES[1] else old_generate
    NetlistEngine.cleanup_enabled = m != MODES[2]

    def guard(meter, folder, row, req):
        assert req["model"] == PRO["model"] and row["task"] == t and row["arm"] == "full"
        assert req["seed"] == p["seeds"][t] + row["ordinal"] - 1
        plan = row["stage"] == "planning"
        same_first = m == MODES[2] and row["ordinal"] == 1
        if plan:
            assert m != MODES[0] and req == read(ref / folder.name / "request.json")
        else:
            if m == MODES[0]:
                assert (
                    not read(d / "bindings.json")
                    and not read(d / "rail_policy.json")["planned"]
                    and not list(d.glob("planning_*"))
                )
                assert CASES[t]["user_requirement"] in req["messages"][1]["content"]
            else:
                assert read(d / "plan.json") == read(ref / "plan.json") and read(d / "bindings.json") == read(
                    ref / "bindings.json"
                )
            if m == MODES[1]:
                assert "Generate one complete Ngspice circuit." in req["messages"][0]["content"]
            if same_first:
                assert req == read(ref / "generation_1/request.json")
        return cached(meter, folder, row, req, verify or plan or same_first)

    r8_cache.restored = guard
    r6_run.run_task(base, p, t)
    if verify:
        expected = ROOT / rel / t / "full"
        for f in [
            d / "result.json",
            d / "history.json",
            d / "bindings.json",
            d / "plan.json",
            *d.glob("attempt_*/binding_gate.json"),
        ]:
            assert read(f) == read(expected / f.relative_to(d))


if __name__ == "__main__":
    if sys.argv[1] == "setup":
        setup()
    else:
        assert sys.argv[1] in ("run", "verify")
        install()
        cat = r6_run.Catalog()
        r6_run.Catalog = lambda: cat
        for row in read(ROOT / "protocol.json")["slots"][int(sys.argv[2]) :: int(sys.argv[3])]:
            if (ROOT / "STOP").exists():
                break
            try:
                run(*row, sys.argv[1] == "verify")
            except Exception:
                (ROOT / "STOP").touch()
                raise
