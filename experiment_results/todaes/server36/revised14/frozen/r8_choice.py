"""Blinded choice of one of two previously generated component plans. No new planning or netlists."""

from concurrent.futures import ThreadPoolExecutor
from statistics import mean
import json, random, sys, re
from r8_run import ROOT, OUT, save, read
from archive import ROOT as PROJECT
from r2_common import table
from r3_synthesis import Timed
from r6_audit import ledger, stats
from r6_catalog import GuardedCatalog
from paired_stats import rows, bootstrap
from revised_catalog import covered

CH = ROOT / "choice"


def setup():
    pools = {x["task"]: x for x in rows("revised3/choices.csv") if x["model"] == "v4"}
    index = {x["task"]: x for x in rows("choice_index.csv") if x["model"] == "v4"}
    assert len(pools) == 50 and set(pools) == set(index)
    rng = random.Random(13242)
    design = []
    for layer in ["board", "electrical"]:
        tasks = sorted(t for t in pools if pools[t]["layer"] == layer)
        seq = [0, 1] * (len(tasks) // 2)
        rng.shuffle(seq)
        assert len(tasks) == len(seq)
        for t, i in zip(tasks, seq):
            archive = pools[t]["archive"]
            obj = read((PROJECT / archive).parent / "candidates.json")
            candidates = obj["candidates"][:2]
            assert [c["index"] for c in candidates] == [0, 1] and all(c["data"] for c in candidates)
            messages = read(OUT / "inputs/plan_choice" / ("v4_" + t + ".json"))
            body = json.loads(messages[1]["content"])
            assert (
                set(body) == {"requirement", "summary", "options"} and body["summary"] == obj["summary"]
            )
            assert all(
                body["options"][label] == obj["candidates"][j]["data"]
                for label, j in json.loads(index[t]["map"]).items()
            )
            body["options"] = {"A": candidates[i]["data"], "B": candidates[1 - i]["data"]}
            messages[1]["content"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
            assert not re.search(
                r'"(?:golden_components|score|selected|matched|recall|component_recall)"\s*:',
                messages[1]["content"],
            )
            save(CH / "prompts" / (t + ".json"), messages)
            design.append(
                dict(t=t, layer=layer, A=i, B=1 - i, source=archive, seed=28171000 + len(design))
            )
    save(
        CH / "protocol.json",
        dict(
            tasks=design,
            rule="1 Flash selection per archived V4 task, 2 original candidates. Balanced A/B positions within layer. No new candidate generation. Compare first, archived similarity plus bonus, and LLM under identical current lookup. Invalid selection scores zero. No judge retries. Measure incremental model cost.",
            cap=len(design),
        ),
    )


def run():
    assert not (ROOT / "STOP").exists()
    p = read(CH / "protocol.json")
    base = CH / "samples"
    base.mkdir(exist_ok=True)

    def one(x):
        if (CH / "STOP").exists() or (ROOT / "STOP").exists():
            return False
        t = x["t"]
        d = base / t
        if (d / "meter.json").exists():
            return True
        try:
            meter = Timed(base, [t], ["pure"], True)
            meter.reuse_roots = []
            meter.read_only = False
            meter.cap = 1
            meter.call(
                t,
                "pure",
                "planning",
                read(CH / "prompts" / (t + ".json")),
                x["seed"],
                max_tokens=16,
                temperature=0,
            )
            save(d / "meter.json", meter.log)
        except Exception:
            (CH / "STOP").touch()
            raise
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert all(list(pool.map(one, p["tasks"])))
    save(CH / "done.json", dict(count=len(p["tasks"])))


def review():
    p = read(CH / "protocol.json")
    base = CH / "samples"
    cat = GuardedCatalog()
    detail = []
    calls = ledger(base, dict(tasks=[x["t"] for x in p["tasks"]], cap=50))
    assert len(calls) == 50
    for x in p["tasks"]:
        t = x["t"]
        d = base / t / "pure/planning_1"
        req = read(d / "request.json")
        assert req["messages"] == read(CH / "prompts" / (t + ".json")) and req["seed"] == x["seed"]
        reply = read(d / "response.json")["choices"][0]["message"]["content"].strip().upper()
        chosen = x[reply] if reply in ("A", "B") else None
        source = PROJECT / x["source"]
        gold = read(source)["golden_components"]
        pool = read(source.parent / "candidates.json")["candidates"][:2]
        ranked = max(pool, key=lambda c: c["score"])["index"]
        rec = []
        missing = []
        for cand in pool:
            parts = [cat.lookup(c) for c in cand["data"]["components"]]
            missing.append(sum(v is None for v in parts))
            rec.append(mean(int(covered(g, [v for v in parts if v])) for g in gold))
        detail.append(
            dict(
                t=t,
                layer=x["layer"],
                a=x["A"],
                reply=reply,
                selected=chosen,
                ranked=ranked,
                first=rec[0],
                second=rec[1],
                similarity=rec[ranked],
                llm=rec[chosen] if chosen is not None else 0,
                missing=missing,
                fee=next(c["cny"] for c in calls if c["task"] == t),
            )
        )
    summary = []
    for layer in ["board", "electrical"]:
        group = [x for x in detail if x["layer"] == layer]
        summary.append(
            dict(
                layer=layer,
                first=mean(r["first"] for r in group),
                similarity=mean(r["similarity"] for r in group),
                llm=mean(r["llm"] for r in group),
                different=sum(r["selected"] != r["ranked"] for r in group),
                invalid=sum(r["selected"] is None for r in group),
                extra_cost=sum(r["fee"] for r in group),
                **bootstrap([(r["t"], 100 * (r["llm"] - r["similarity"])) for r in group]),
            )
        )
    for label, items in [("cases", detail), ("calls", calls), ("summary", summary)]:
        table(CH / (label + ".csv"), items)
    save(CH / "bill.json", stats(calls))
    print(stats(calls), summary)


if __name__ == "__main__":
    for mode in sys.argv[1:]:
        {"prepare": setup, "run": run, "review": review}[mode]()
