"""Fixed planning ablation, conditional diagnostics and two new-seed development replications."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from copy import deepcopy
import sys, subprocess
from r6_run import (
    R6,
    OUT,
    CASES,
    REQUEST,
    read,
    save,
    Catalog,
    Meter,
    record,
    rc_check,
    plan_full,
    select,
    synth,
    support,
    bindings_for,
    result,
    assess,
)
from r2_common import score2
from r3_synthesis import Timed, generate, netlist_engine, EXPERTS, public_target
from r4_adapter import export
from r6c_paths import path_notes
from r2_common import statements
from r6_names import equivalent
from budget_replay import ArchiveClient, RequestCaptured

R7 = OUT / "revised7"
SRC = R6 / "medium"
BASE = read(SRC / "protocol.json")
TASKS = BASE["tasks"]


def setup():
    assert len(TASKS) == 8 and BASE["model"] == REQUEST
    cases = []
    for t in TASKS:
        for arm in ["full", "pure", "feedback"]:
            f = SRC / t / arm
            norm = f / "attempt_1/normalization.json"
            if not norm.exists() or read(f / "result.json")["passed"]:
                continue
            diag = path_notes(statements(read(norm)["normalized"]), CASES[t])
            if diag:
                assert (f / "generation_2/request.json").exists()
                cases.append(dict(task=t, arm=arm, notes=diag))
    assert len(cases) == 4
    seeds = {
        k: {t: base + 10 * i + 1 for i, t in enumerate(TASKS)}
        for k, base in [("text", 27103000), ("repeat1", 27104000), ("repeat2", 27105000)]
    }
    save(
        R7 / "design.json",
        dict(
            tasks=TASKS,
            model=REQUEST,
            seeds=seeds,
            diagnostics=cases,
            caps=dict(text=48, paths=8, repeat1=104, repeat2=104),
            arms=dict(
                text=["keep", "omit"],
                paths=["old", "new"],
                repeat1=["full", "pure"],
                repeat2=["full", "pure"],
            ),
            order="Alternate by task. Reverse order for repeat2.",
            text="R6b Full planning, components, bindings and first prompt fixed. Only remove planner elaboration block during generation. Include identical old preparation costs in both. Same new feedback. Up to three generations, independent first joint pass stop.",
            paths="All R6b unsuccessful Full, Pure and feedback trials with new connection diagnostics on first draft. Second prompt vs same prompt plus new diagnoses. Same seed. One fresh request each.",
            choice="Omit only if first, effective and additional interface-filtered counts do not decline, and all-in cost drops. Otherwise retain. Freeze selection for both repetitions.",
            release="Two fresh 8-task Full/Pure paired replications. Each requires effective Full >=6, interface-filtered Full >= Pure and Full cost/effective <=1.5 times Pure, both denominators nonzero. Compare cost also without caching. No automatic full benchmark or use of held-out tasks.",
        ),
    )
    for t in TASKS:
        f = SRC / t / "full"
        p = read(f / "plan.json")
        summary = read(f / "candidates.json")["summary"]
        block = "\n\nPlanner elaboration:\n" + summary
        assert p["elaborated_requirement"].count(block) == 1
        for mode in ["keep", "omit"]:
            plan = deepcopy(p)
            expert = EXPERTS[plan["circuit_type"]]()
            expert.set_targets(public_target(CASES[t]))
            netlist_engine.component_bindings = bindings_for
            e = netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
            e.client = ArchiveClient()
            e.client.response = None
            req = read(f / "generation_1/request.json")
            req["seed"] = seeds["text"][t]
            if mode == "omit":
                assert req["messages"][-1]["content"].count(block) == 1
                req["messages"][-1]["content"] = req["messages"][-1]["content"].replace(block, "")

            try:
                generate(e, expert, plan, f, "full", req["seed"], [])
            except RequestCaptured:
                pass
            if mode == "omit":
                e.client.request["messages"][-1]["content"] = e.client.request["messages"][-1][
                    "content"
                ].replace(block, "")
            assert e.client.request["messages"] == req["messages"] and e.last_component_bindings == read(
                f / "bindings.json"
            )
            save(R7 / "targets" / t / (mode + ".json"), req)
    save(R7 / "ready.json", dict(tasks=TASKS))


class Guard(Meter):
    def call(self, task, arm, phase, messages, seed, **opts):
        if (R7 / "STOP").exists():
            raise RuntimeError("halt")
        if phase == "generation" and getattr(self, "drop", None):
            messages = deepcopy(messages)
            messages[-1]["content"] = messages[-1]["content"].replace(self.drop, "")
            assert self.drop not in str(messages[-1]["content"])
        if self.root.name in ("keep", "omit"):
            assert arm == "full" and phase == "generation"
            if not self.log:
                target = read(R7 / "targets" / task / (self.root.name + ".json"))
                assert target["messages"] == messages and target["seed"] == seed
        return super().call(task, arm, phase, messages, seed, **opts)


def names(h):
    if len(h) < 2 or not h[-1]["passed"]:
        return False
    return any(bool(d and any(d)) for d in [equivalent(x["deck"], h[-1]["deck"]) for x in [h[0], h[-2]]])


def trial(stage, t, mode, design, cat):
    root = R7 / stage / mode
    seed = design["seeds"][stage][t]
    case = CASES[t]
    arm = "full" if stage == "text" else mode
    folder = root / t / arm
    folder.mkdir(parents=True)
    meter = Guard(root, [t], [arm], True)
    meter.cap = 3 if stage == "text" else (6 if arm == "full" else 7)
    req = case["user_requirement"]
    if stage == "text":
        src = SRC / t / "full"
        plan = read(src / "plan.json")
        data = read(src / "retrieved.json")
        plan["elaborated_requirement"] = plan["elaborated_requirement"].split(
            "\nShared public interface:\n"
        )[0]
        selection = mode
    else:
        selection = read(R7 / "decision.json")["selected"]
        if arm == "full":
            plan, data = plan_full(meter, t, req, seed, folder, cat)
        else:
            plan, data = select(meter, t, seed, cat)
            if plan:
                plan["elaborated_requirement"] = req
    if plan:
        if arm == "full" and selection == "omit":
            meter.drop = (
                "\n\nPlanner elaboration:\n"
                + read((src if stage == "text" else folder) / "candidates.json")["summary"]
            )
        save(folder / "bindings.json", bindings_for(plan["components"], data))
    h, error = synth(meter, t, arm, seed, folder, plan, data, support)
    save(folder / "history.json", h)
    record(folder)
    for f in folder.glob("generation_*/rc_advice.json"):
        save(f.parent / "rc_comparison.json", rc_check(read(f), folder, int(f.parent.name[-1])))
    row = result(t, arm, h, error)
    row.update(first=bool(h and h[0]["passed"]), filtered=row["effective"] and not names(h))
    if stage == "text":
        assert read(folder / "generation_1/request.json") == read(R7 / "targets" / t / (mode + ".json"))
        assert read(folder / "bindings.json") == read(src / "bindings.json")
    for i, item in enumerate(h, 1):
        w = folder / f"attempt_{i}"
        if (w / "normalization.json").exists():
            save(w / "binding_gate.json", assess(folder, w, case, cat, w / "core"))
    save(folder / "result.json", row)
    save(folder.parent / "meter.json", meter.log)
    print(stage, t, mode, row["first"], row["effective"], flush=True)


def path_trial(q, mode):
    t = q["task"]
    a = q["arm"]
    src = SRC / t / a
    root = R7 / "paths" / mode
    f = root / t / a
    case = CASES[t]
    original = read(src / "generation_2/request.json")
    req = deepcopy(original)
    if mode == "new":
        req["messages"][-1]["content"] += "\nRepair diagnostics from port connectivity:\n" + "\n".join(
            q["notes"].values()
        )
    assert not (R7 / "STOP").exists()
    m = Timed(root, [t], [a], True)
    m.cap = 1
    resp = m.call(t, a, "generation", req["messages"], req["seed"])
    assert req == read(f / "generation_1/request.json")
    first = read(src / "history.json")[0]
    work = f / "attempt_1"
    problem = ""
    text = None
    try:
        if a == "feedback":
            work.mkdir()
            text, _ = export(resp.choices[0].message.content, [], work)
        else:
            netlist_engine.component_bindings = bindings_for
            plan = read(src / "plan.json")
            expert = EXPERTS[plan["circuit_type"]]()
            expert.set_targets(public_target(case))
            engine = netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)
            engine.client = ArchiveClient()
            engine.client.response = resp.choices[0].message.content
            text = generate(engine, expert, plan, src, "full", req["seed"] - 1, [first])
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        problem = type(exc).__name__
    ev = score2(text, case, work) if text else dict(passed=False)
    h = [first, dict(deck=text, passed=ev["passed"])]
    row = result(t, a, h, problem)
    row.update(first=False, filtered=row["effective"] and not names(h), measured=ev.get("measured"))
    save(f / "result.json", row)
    save(f / "history.json", h)
    print(t, a, mode, ev["passed"], flush=True)


def execute(stage, key):
    design = read(R7 / "design.json")
    assert stage in design["arms"]
    modes = design["arms"][stage]
    idx = int(key)
    if (idx + (stage == "repeat2")) % 2:
        modes = modes[::-1]
    if stage == "paths":
        for mode in modes:
            path_trial(design["diagnostics"][idx], mode)
    else:
        cat = Catalog()
        t = TASKS[idx]
        for mode in modes:
            trial(stage, t, mode, design, cat)


def launch(stage):
    assert read(R7 / "ready.json")["tasks"] == TASKS
    design = read(R7 / "design.json")
    assert stage in design["arms"]
    if stage.startswith("repeat"):
        assert read(R7 / "decision.json")["selected"] in ("keep", "omit")
    dest = R7 / stage
    dest.mkdir()
    count = len(design["diagnostics"]) if stage == "paths" else len(TASKS)

    def job(i):
        if (R7 / "STOP").exists():
            return False
        with (dest / f"{i}.log").open("x") as f:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--one", stage, str(i)],
                stdout=f,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (R7 / "STOP").touch()
        print(i, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=2 if stage == "paths" else 4) as pool:
        assert all(list(pool.map(job, range(count))))
    if stage == "paths":
        for mode in design["arms"][stage]:
            for parent in (dest / mode).glob("eda_*"):
                save(
                    parent / "meter.json",
                    [read(f) for f in sorted(parent.glob("*/generation_1/meter.json"))],
                )
    save(dest / "complete.json", dict(count=count))


if __name__ == "__main__":
    if sys.argv[1:] == ["--setup"]:
        setup()
    if sys.argv[1:2] == ["--live"]:
        launch(sys.argv[2])
    if sys.argv[1:2] == ["--one"]:
        execute(*sys.argv[2:])
