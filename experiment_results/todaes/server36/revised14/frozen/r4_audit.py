"""Join request and usage, confirm stopping rules, and isolate CE sizing in separate runs."""

from datetime import datetime, timedelta, timezone

from paired_stats import rows
from r2_common import REQUEST, TASKS, json, read, save, table
from r4_paired import LIMITS, R4
from recoveries import rename


def billing():
    prices = read(R4 / "pricing.json")["model_prices"]
    rates = {
        (p["coordinateDesc"].split()[-1].startswith("2点"), p["componentCode"]): float(
            p["realTimePriceCnyUnit"]
        )
        / 1000
        for p in prices
    }
    calls = []
    for req in sorted(R4.glob("**/request.json")):
        f = req.parent
        request = read(req)
        response = read(f / "response.json")
        meter = read(f / "meter.json")
        u = response["usage"]
        assert (
            request["model"] == response["model"] == meter["model"] == REQUEST
            and request["seed"] == meter["seed"]
        )
        assert response["choices"][0]["finish_reason"] == "stop" and request["extra_body"] == {
            "enable_thinking": False
        }
        assert (
            meter["tokens"] == u["total_tokens"] == meter["input"] + meter["output"]
            and meter["output"] == u["completion_tokens"]
        )
        h = datetime.fromtimestamp(meter["created"], tz=timezone(timedelta(hours=8))).hour
        peak = 2 <= h < 8
        i, o, c = meter["input"], meter["output"], meter["cached"]
        assert (
            i == u["prompt_tokens"]
            and c == u["prompt_cache_hit_tokens"]
            and i - c == u["prompt_cache_miss_tokens"]
        )
        a, b, d = [rates[peak, k] for k in ("input-tokens", "output-tokens", "cached-input-tokens")]
        path = f.relative_to(R4)
        calls.append(
            dict(
                batch=path.parts[0],
                path=str(path),
                seconds=read(f / "timing.json")["seconds"],
                **meter,
                estimate=round((i - c) * a + o * b + c * d, 8),
                uncached=round(i * a + o * b, 8),
            )
        )
    assert len(calls) == len(list(R4.glob("**/response.json")))
    table(R4 / "calls.csv", calls)
    budgets = []
    for name in sorted({r["batch"] for r in calls}):
        a = [x for x in calls if x["batch"] == name]
        budgets.append(
            dict(
                batch=name,
                calls=len(a),
                tokens=sum(x["tokens"] for x in a),
                cny=round(sum(x["estimate"] for x in a), 8),
            )
        )
    table(R4 / "batches.csv", budgets)
    return [x for x in calls if x["batch"] == "paired"]


def paired(ledger):
    path = R4 / "paired"
    pairs = read(path / "records.json")
    assert len(pairs) == len(set((r["task"], r["arm"]) for r in pairs)) == 16
    assert len(ledger) == len(read(path / "meter.json")) <= 80
    old = {(x["task"], x["arm"]): x for x in rows("revised3/trials.csv")}
    detail = []
    allsteps = []
    for x in pairs:
        t, a = x["task"], x["arm"]
        folder = path / t / a
        history = read(folder / "history.json")
        assert (
            x == read(folder / "result.json")
            and not any(i["passed"] for i in history[:-1])
            and bool(history and history[-1]["passed"]) == x["passed"]
        )
        assert all(
            x[k]
            == (x["passed"] and len(history) > 1 and rename(history[j]["deck"], history[-1]["deck"]))
            for k, j in [("first_rename", 0), ("last_rename", -2)]
        )
        calls = [v for v in ledger if (v["task"], v["arm"]) == (t, a)]
        planning = [v for v in calls if v["stage"] == "planning"]
        generation = [v for v in calls if v["stage"] == "generation"]
        assert len(generation) == len(history) <= 3 and len(planning) <= LIMITS[a][0]
        assert all(
            r["seed"] == read(path / "protocol.json")["seeds"][t] + r["ordinal"] - 1 for r in generation
        )
        if a == "full":
            assert len(planning) == 3
        events = []
        selected = read(folder / "selection.json") if (folder / "selection.json").exists() else []
        for i, item in enumerate(history, 1):
            d = folder / f"attempt_{i}"
            ev = read(d / "score.json") if (d / "score.json").exists() else {}
            norm = read(d / "normalization.json") if (d / "normalization.json").exists() else {}
            if ev:
                assert ev["passed"] == item["passed"]
            events.extend(item.get("events", []))
            same = i > 1 and bool(item["deck"]) and item["deck"] == history[i - 2]["deck"]
            allsteps.append(
                dict(
                    task=t,
                    arm=a,
                    attempt=i,
                    passed=item["passed"],
                    measured=ev.get("measured"),
                    failure_stage=ev.get("failure_stage"),
                    sizing=(d / "sizing.json").exists(),
                    same_as_last=same,
                    aliases=json.dumps(norm.get("renamed")),
                    notes=json.dumps(norm.get("wiring")),
                    feedback=item["feedback"][:640],
                    path=str(d.relative_to(R4)),
                )
            )
        detail.append(
            dict(
                **x,
                prior=old[t, a]["effective"],
                first_pass=bool(history and history[0]["passed"]),
                calls=len(calls),
                planning=len(planning),
                selected=" ".join(selected),
                events=json.dumps(events),
                plan_tokens=sum(z["tokens"] for z in planning),
                gen_tokens=sum(z["tokens"] for z in generation),
                tokens=sum(z["tokens"] for z in calls),
                plan_cny=round(sum(z["estimate"] for z in planning), 8),
                gen_cny=round(sum(z["estimate"] for z in generation), 8),
                estimate=round(sum(z["estimate"] for z in calls), 8),
            )
        )
    table(R4 / "trials.csv", detail)
    table(R4 / "attempts.csv", allsteps)
    summary = []
    stages = []
    for arm in LIMITS:
        items = [r for r in detail if r["arm"] == arm]
        sub = [r for r in ledger if r["arm"] == arm]
        n = len(items)
        passed = sum(r["effective"] for r in items)
        assert n == 4
        values = {
            k: round(sum(x[k] for x in sub), 8)
            for k in ["input", "output", "cached", "tokens", "estimate", "uncached"]
        }
        summary.append(
            dict(
                arm=arm,
                n=n,
                passed=sum(x["passed"] for x in items),
                effective=passed,
                first_pass=sum(x["first_pass"] for x in items),
                calls=len(sub),
                **values,
                cny_per_task=round(values["estimate"] / n, 8),
                cny_per_pass=round(values["estimate"] / passed, 8) if passed else None,
                uncached_per_pass=round(values["uncached"] / passed, 8) if passed else None,
                tokens_per_pass=values["tokens"] / passed if passed else None,
            )
        )
        categories = {
            "planning": lambda z: z["stage"] == "planning",
            "generation": lambda z: z["stage"] == "generation",
            "first": lambda z: z["stage"] == "generation" and z["ordinal"] == 1,
            "repair": lambda z: z["stage"] == "generation" and z["ordinal"] > 1,
        }
        if arm == "full":
            categories.update(
                summary=lambda z: z["stage"] == "planning" and z["ordinal"] == 1,
                candidates=lambda z: z["stage"] == "planning" and z["ordinal"] > 1,
            )
        for label, predicate in categories.items():
            s = [v for v in sub if predicate(v)]
            stages.append(
                dict(
                    arm=arm,
                    section=label,
                    calls=len(s),
                    tokens=sum(z["tokens"] for z in s),
                    estimate=round(sum(z["estimate"] for z in s), 8),
                )
            )
    base = next(x for x in summary if x["arm"] == "feedback")["cny_per_pass"]
    for x in summary:
        x["relative_to_feedback"] = x["cny_per_pass"] / base if x["cny_per_pass"] and base else None
        z = next(r for r in detail if r["task"] == "eda_007" and r["arm"] == x["arm"])
        x["ce_first_pass"] = z["first_pass"]
        x["ce_repair_denominator"] = int(not z["first_pass"] and z["generations"] > 0)
        x["ce_repaired"] = int(x["ce_repair_denominator"] and z["effective"])
        x["ce_tool"] = any(
            r["task"] == "eda_007" and r["arm"] == x["arm"] and r["sizing"] for r in allsteps
        )
    contrasts(detail, summary)
    table(R4 / "stages.csv", stages)
    table(R4 / "summary.csv", summary)


def contrasts(detail, summary):
    keyed = {(x["task"], x["arm"]): x["effective"] for x in detail}
    records = []
    for a in ("pure", "feedback", "reuse"):
        w = [t for t in TASKS if keyed[t, "full"] and not keyed[t, a]]
        loss = [t for t in TASKS if not keyed[t, "full"] and keyed[t, a]]
        records.append(
            dict(
                other=a,
                full_only=len(w),
                other_only=len(loss),
                tie=4 - len(w) - len(loss),
                net=len(w) - len(loss),
                wins=" ".join(w),
                losses=" ".join(loss),
            )
        )
    table(R4 / "contrasts.csv", records)
    f, b = [next(x for x in summary if x["arm"] == a) for a in ("full", "feedback")]
    save(
        R4 / "decision.json",
        dict(
            hold=f["effective"] < b["effective"]
            or not f["effective"]
            or (b["effective"] and f["cny_per_pass"] > b["cny_per_pass"]),
            cost_ratio=f["cny_per_pass"] / b["cny_per_pass"]
            if f["effective"] and b["effective"]
            else None,
            automatic_scale=False,
        ),
    )


if __name__ == "__main__":
    paired(billing())
