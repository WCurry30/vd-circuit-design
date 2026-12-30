"""Common synthesis with the same evaluator as R2 and optional feedback augmentation."""

from time import perf_counter

from pilot_revised import (
    EXPERTS,
    FORMAL,
    MODEL_CONTRACT,
    _normalize_circuit_type,
    generate,
    netlist_engine,
    public_target,
    rename,
)
from r2_common import CASES, Ledger, SimpleNamespace, redact, save, score2
from r3_symbols import bindings_for


class Timed(Ledger):
    def call(self, task, arm, phase, *args, **kwargs):
        prev = sum(x["task"] == task and x["arm"] == arm and x["stage"] == phase for x in self.log)
        if phase == "planning" and arm == "full" and prev >= 3:
            raise RuntimeError("two candidates only")
        start = perf_counter()
        resp = super().call(task, arm, phase, *args, **kwargs)
        elapsed = perf_counter() - start
        timing = self.root / task / arm / f"{phase}_{prev + 1}" / "timing.json"
        if not timing.exists():
            save(timing, dict(seconds=elapsed))
        if resp.choices[0].finish_reason == "length":
            from r2_common import read

            assert self.log[-1]["output"] == read(timing.parent / "request.json")["max_tokens"]
            return resp
        if resp.choices[0].finish_reason != "stop":
            raise RuntimeError("provider finish anomaly")
        return resp


def result(task, arm, h, error=""):
    ok = bool(h and h[-1]["passed"])
    first = ok and len(h) > 1 and rename(h[0]["deck"], h[-1]["deck"])
    last = ok and len(h) > 1 and rename(h[-2]["deck"], h[-1]["deck"])
    return dict(
        task=task,
        arm=arm,
        passed=ok,
        first_rename=first,
        last_rename=last,
        effective=ok and not (first or last),
        error=error,
        generations=len(h),
    )


def synth(meter, task, arm, seed, folder, plan, data, assist=None):
    if not plan:
        return [], "binding_failed"
    netlist_engine.component_bindings = bindings_for
    case = CASES[task]
    req = case["user_requirement"]
    route = _normalize_circuit_type(req, "amplifier")
    plan["circuit_type"] = route
    plan["elaborated_requirement"] += (
        "\nShared public interface:\n"
        + case["interface"]
        + "\nPublic topology acceptance scope:\n"
        + FORMAL["public_topology_scope"][case["topology"]]
    )
    plan["model_contract"] = (
        MODEL_CONTRACT + "\nStart with a device or * comment. Every title must start with *."
    )
    save(folder / "retrieved.json", data)
    save(folder / "plan.json", plan)
    expert = EXPERTS[route]()
    expert.set_targets(public_target(case))
    engine = netlist_engine.NetlistEngine.__new__(netlist_engine.NetlistEngine)

    def call(**req):
        return meter.call(task, arm, "generation", req["messages"], req["seed"])

    engine.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=call)))
    history = []
    for n in range(1, 4):
        try:
            text = generate(
                engine,
                expert,
                plan,
                folder,
                "equal_call" if arm == "equal_call" else "full",
                seed,
                history,
            )
        except (ValueError, TypeError, AttributeError) as exc:
            if not engine.last_response:
                raise
            history.append(
                dict(
                    attempt=n,
                    deck=None,
                    feedback="Invalid SPICE: " + redact(str(exc))[:240],
                    passed=False,
                )
            )
            continue
        if engine.last_component_bindings != bindings_for(plan["components"], data):
            raise RuntimeError("binding mismatch")
        ev = score2(text, case, folder / f"attempt_{n}")
        history.append(
            dict(attempt=n, deck=text, feedback=redact(ev["detail"] or ""), passed=ev["passed"])
        )
        if ev["passed"]:
            break
        if assist and n < 3:
            history[-1]["feedback"] += assist(case, folder / f"attempt_{n}", ev)
    return history, ""
