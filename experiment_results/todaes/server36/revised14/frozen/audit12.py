"""Build all five arms. Retain earlier records of every affected slot separately."""

import shutil, sys
from pathlib import Path
from r8_run import OUT, read, save
from r9_summary import aggregate, load, write
import r9_audit
from facts12 import expected

ROOT = OUT / "revised12"
OLD = OUT / "revised11"
BASE = read(OLD / "protocol.json")
AC = read(ROOT / "ac_selection.json")
PL = read(ROOT / "planner_selection.json")
SEL = {k: dict(v, reason="evaluation facts only") for k, v in AC.items()} | PL


def config(job, k):
    assert job == "main"
    p = read(ROOT / "protocol.json")["blocks"][k]
    p["origins"] = {t: ["revised11/main/" + k, "revised11/quantity/trials"] for t in p["tasks"]}
    return p


def assemble():
    assert (
        all((ROOT / (s + "_done.json")).exists() for s in ["ac", "planner"]) and not (ROOT / "STOP").exists()
    )
    prev = ROOT / "previous"
    prev.mkdir()
    for name in ("delivery", "trials", "calls", "components", "attempts", "terminal"):
        kind = "diagnostics" if name == "terminal" else "unified"
        shutil.copyfile(OLD / kind / (name + ".csv"), prev / (name + ".csv"))
    qt = OLD / "quantity"
    source = read(qt / "policy.json")["source"]
    pre = source.split("/")[1]
    ex = []
    for x in load(qt / "calls.csv"):
        if x["stage"] != "generation":
            continue
        ex.append(
            dict(
                response_id=read(qt / "trials" / x["path"] / "response.json")["id"],
                path="main/" + pre + "/" + x["path"],
                estimated_cny=x["cny"],
            )
        )
    write(prev / "quantity.csv", ex)
    for f in ("inputs/cases.json", "pricing.json"):
        save(ROOT / f, read(OLD / f))
    save(ROOT / "selection.json", SEL)
    save(ROOT / "protocol.json", BASE)
    save(
        ROOT / "policy.json",
        dict(
            live_limit=sum(4 - v["start"] for v in SEL.values() if not v.get("quantity")),
            reference="revised11",
            model=BASE["model"],
            screens=["screen_ac.csv", "ranking.csv"],
            exclude="transport attempts without responses are logged separately",
            scope="development only, every changed arm and all unchanged trials",
        ),
    )
    n = 0
    messages = []
    for k, p in BASE["blocks"].items():
        for t in p["tasks"]:
            task = Path("main") / k / t
            d = ROOT / task
            d.mkdir(parents=True)
            meter = []
            for a in p["orders"][t]:
                tid = str(task / a)
                orig = OLD / task / a
                dest = d / a
                src = orig
                if tid in SEL:
                    src = ROOT / SEL[tid]["branch"] / k / t / a
                    shutil.copytree(orig, ROOT / "baseline" / tid)
                    start = SEL[tid]["start"]
                    h = read(src / "history.json")
                    assert len(h) >= start and [x["deck"] for x in h[: start - 1]] == [
                        x["deck"] for x in read(orig / "history.json")[: start - 1]
                    ]
                shutil.copytree(src, dest)
                meter.extend(x for x in read(src.parent / "meter.json") if x["arm"] == a)
                if tid not in SEL:
                    n += 1
                    for path in dest.glob("*/response.json"):
                        origpath = path.parent / "origin.json"
                        origpath.rename(path.parent / "inherited_origin12.json")
                        save(
                            origpath,
                            dict(
                                reused=True,
                                path=str(Path("revised11") / task / a / path.parent.name),
                                why="unaffected trial",
                            ),
                        )
                if a in ("feedback", "reuse"):
                    assert not any(
                        (dest / x).exists() for x in ["bindings.json", "plan.json", "retrieved.json"]
                    )
                    hist = read(dest / "history.json")
                    for i in range(1, len(hist) + 1):
                        f = dest / f"generation_{i}"
                        m = read(f / "request.json")["messages"]
                        if i == 1:
                            assert read(f / "response.json") == read(orig / "generation_1/response.json")
                        assert not any(
                            (f / file).exists()
                            for file in ["advice.json", "rc_advice.json", "diagnostics.json", "action.json"]
                        )
                        assert len(m) == 2 * i
                        for j in range(2, i + 1):
                            assert m[2 * j - 1]["content"] == expected(dest, j), (tid, i, j)
                            assert (
                                m[2 * j - 2]["content"]
                                == read(dest / f"generation_{j - 1}/response.json")["choices"][0]["message"][
                                    "content"
                                ]
                            )
                        messages.append(
                            dict(
                                trial_id=tid,
                                turn=i,
                                history=len(m),
                                reused=int(read(f / "origin.json")["reused"]),
                                feedback=m[-1]["content"] if i > 1 else "",
                            )
                        )
            save(d / "meter.json", meter)
            save(d / "records.json", [read(d / a / "result.json") for a in p["orders"][t]])
    assert n == 300 - len(SEL)
    write(ROOT / "ac_messages.csv", messages)
    save(ROOT / "main/done.json", dict(archived_trials=n))


if __name__ == "__main__":
    if len(sys.argv) == 1:
        assemble()
    r9_audit.ROOT = ROOT
    r9_audit.config = config
    for k in sys.argv[1:] or ["1", "2", "3"]:
        r9_audit.verify(k, "audit_ok")
    aggregate(ROOT, ROOT / "results", ["1", "2", "3"])
