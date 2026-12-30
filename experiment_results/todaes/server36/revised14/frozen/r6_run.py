"""One task per process. Same first prompt for the independent control, never copy generations."""

import sys, subprocess, random
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from r2_common import CASES, read, save, REQUEST, TASKS
from r4_paired import (
    LoopMeter,
    plan_full,
    select,
    analog,
    support,
    synth,
    result,
    record,
    bindings_for,
    CELLS,
)
from r5_rules import assess
from r9_catalog import Catalog
from r6_feedback import advice, rc_check
from r2_common import OUT

R6 = OUT / "revised6/catalog_patch"
SCOPE = read(R6 / "scope.json")
LIMITS = {"full": (3, 3), "pure": (4, 3), "feedback": (0, 3), "reuse": (1, 3), "equal_call": (0, 3)}


class Meter(LoopMeter):
    def call(self, task, arm, phase, messages, seed, **opts):
        if (self.root / "STOP").exists():
            raise RuntimeError("batch halted")
        if phase == "generation" and arm in ("pure", "full", "equal_call"):
            from r8_rules import constrain, rail_plan

            folder = self.root / task / arm
            policy = rail_plan(read(folder / "plan.json"), CASES[task]["user_requirement"])
            if not (folder / "rail_policy.json").exists():
                save(folder / "rail_policy.json", policy)
            messages = deepcopy(messages)
            messages[0]["content"] = constrain(messages[0]["content"], policy)
        if arm == "equal_call":
            assert phase == "generation"
            first = self.root / task / "full/generation_1/request.json"
            if first.exists():
                assert messages == read(first)["messages"]
        if phase == "generation" and arm in ("full", "pure"):
            n = 1 + sum(x["task"] == task and x["arm"] == arm and x["stage"] == phase for x in self.log)
            if n > 1 and (note := advice(self.root / task / arm, CASES[task], n)):
                messages = deepcopy(messages)
                messages[-1]["content"] += note
        resp = super().call(task, arm, phase, messages, seed, **opts)
        if len(self.log) > self.cap:
            raise RuntimeError("cap")
        return resp


def protocol(batch):
    assert batch == "medium"
    tasks = SCOPE["medium"]
    arms = SCOPE["arms"]
    assert set(tasks).isdisjoint(TASKS)
    assert len(tasks) == len(set(tasks)) and all(t in CASES for t in tasks)
    rng = random.Random(221256)
    orders = {}
    for t in tasks:
        order = arms.copy()
        rng.shuffle(order)
        orders[t] = order
    seeds = {t: 261220000 + 10 * i + 1 for i, t in enumerate(tasks)}
    return dict(
        tasks=tasks,
        arms=arms,
        orders=orders,
        seeds=seeds,
        model=REQUEST,
        limits={a: list(LIMITS[a]) for a in arms},
        cap=sum(sum(LIMITS[a]) for a in arms) * len(tasks),
        cells=CELLS,
        scope=SCOPE,
    )


def run_task(root, p, t):
    seed = p["seeds"][t]
    case = CASES[t]
    req = case["user_requirement"]
    arms = p["orders"][t]
    dest = root / t
    dest.mkdir()
    meter = Meter(root, [t], arms, True)
    meter.cap = sum(sum(LIMITS[a]) for a in arms)
    meter.reuse_roots = p["origins"][t]
    meter.read_only = p.get("read_only", False)
    cat = Catalog() if set(arms) - {"feedback", "reuse"} else None
    records = []
    full = plan_full(meter, t, req, seed, dest / "full", cat) if "full" in arms else None
    for a in arms:
        folder = dest / a
        if a in ("feedback", "reuse"):
            h, error = analog(meter, t, a, seed, folder)
        else:
            if a == "pure":
                plan, data = select(meter, t, seed, cat)
                if plan:
                    plan["elaborated_requirement"] = req
            else:
                plan, data = deepcopy(full)
            if plan:
                save(folder / "bindings.json", bindings_for(plan["components"], data))
            h, error = synth(
                meter,
                t,
                a,
                seed + (p["control_offset"][t] if a == "equal_call" else 0),
                folder,
                plan,
                data,
                None if a == "equal_call" else support,
            )
        save(folder / "history.json", h)
        record(folder)
        for f in folder.glob("generation_*/rc_advice.json"):
            save(f.parent / "rc_comparison.json", rc_check(read(f), folder, int(f.parent.name[-1])))
        row = result(t, a, h, error)
        save(folder / "result.json", row)
        records.append(row)
        for i, trial in enumerate(h, 1):
            if not trial["deck"]:
                continue
            work = folder / f"attempt_{i}"
            if not (work / "normalization.json").is_file():
                continue
            audit = assess(folder, work, case, cat, work / "core")
            save(work / "binding_gate.json", audit)
        print("DONE", t, a, row["effective"], flush=True)
    save(dest / "records.json", records)
    save(dest / "meter.json", meter.log)


def main(batch, task=None):
    assert batch == "medium" and REQUEST == SCOPE["model"]
    p = protocol(batch)
    root = R6 / batch
    if task:
        assert task in p["tasks"] and p == read(root / "protocol.json")
        try:
            run_task(root, p, task)
        except Exception:
            (root / "STOP").touch()
            raise
        return
    root.mkdir(parents=True)
    save(root / "protocol.json", p)

    def execute(t):
        if (root / "STOP").exists():
            return False
        with (root / (t + ".log")).open("x") as stream:
            r = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).resolve()), "--live", batch, t],
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        if r.returncode:
            (root / "STOP").touch()
        print(t, r.returncode, flush=True)
        return not r.returncode

    with ThreadPoolExecutor(max_workers=4) as pool:
        complete = list(pool.map(execute, p["tasks"]))
    assert all(complete)
    save(root / "completed.json", dict(tasks=p["tasks"]))


if __name__ == "__main__" and sys.argv[1:2] == ["--live"]:
    main(*sys.argv[2:])
