"""Offline reconstruction of observed queries and binding errors, without new model requests."""

import json
from r8_run import ROOT, CASES, read, save
from r3_paired import Picker, parse
from r6_catalog import GuardedCatalog
from r2_common import table
from archive import ROOT as PROJECT
import sys, platform
from importlib.metadata import distributions


def collect():
    out = ROOT / "inputs"
    out.mkdir()
    save(
        out / "environment.json",
        dict(
            python=sys.version,
            platform=platform.platform(),
            packages=sorted((p.name, p.version) for p in distributions()),
        ),
    )
    save(out / "cases.json", CASES)
    for x in read(ROOT / "choice/protocol.json")["tasks"]:
        src = PROJECT / x["source"]
        save(
            out / (x["t"] + ".json"),
            dict(
                source=x["source"],
                gold=read(src)["golden_components"],
                pool=read(src.parent / "candidates.json"),
            ),
        )


def main():
    dest = ROOT / "binding_review"
    dest.mkdir()
    cat = GuardedCatalog()
    queries = []
    failures = []
    for folder in sorted((ROOT / "main").glob("*/*/*")):
        if folder.name not in ("pure", "full"):
            continue
        k, t, a = folder.relative_to(ROOT / "main").parts
        meta = dict(k=k, t=t, arm=a)
        status = read(folder / "result.json")["error"]

        def log(turn, option, c, lib):
            variant = None
            if c["search_query"].strip().lower() == "supply" and not lib:
                variant = (cat.lookup(dict(c, search_query="Power_Symbol")) or {}).get("lib_id")
            queries.append(
                dict(
                    **meta,
                    turn=turn,
                    option=option,
                    query=c["search_query"],
                    parameters=json.dumps(c.get("parameters"), ensure_ascii=False),
                    lib=lib,
                    alternative=variant,
                )
            )

        if a == "full":
            if (folder / "plan.json").exists():
                data = read(folder / "retrieved.json")
                for c in read(folder / "plan.json")["components"]:
                    log(0, c["uid"], c, (data.get(c["uid"]) or {}).get("lib_id"))
            else:
                for i in (2, 3):
                    ans = read(folder / f"planning_{i}/response.json")["choices"][0]["message"][
                        "content"
                    ]
                    try:
                        bad = [c["uid"] for c in parse(ans)["components"] if c.get("quantity") == 0]
                    except (KeyError, ValueError, TypeError):
                        bad = []
                    failures.append(
                        dict(
                            **meta,
                            turn=i,
                            finish="candidate",
                            reason="invalid candidate",
                            mismatch=json.dumps(bad),
                        )
                    )
            continue
        picker = Picker(CASES[t]["user_requirement"], cat)
        bound = False
        for d in sorted(folder.glob("planning_*")):
            turn = int(d.name[-1])
            resp = read(d / "response.json")["choices"][0]
            req = read(d / "request.json")["messages"]
            assert req[1:] == picker.messages[1:], (folder, turn)
            ans = resp["message"]["content"]
            mismatch = []
            try:
                obj = parse(ans)
                if "queries" in obj:
                    if len(obj["queries"]) > 32:
                        raise ValueError("query limit")
                    n = len(picker.options)
                    picker.search(obj["queries"])
                    for key, (q, v) in list(picker.options.items())[n:]:
                        log(
                            turn,
                            key,
                            dict(search_query=q, parameters=picker.specs[key]),
                            (v or {}).get("lib_id"),
                        )
                    reason = "query"
                else:
                    for x in obj["components"]:
                        key = x.get("option")
                        q, v = picker.options.get(key, (None, None))
                        got = (v or {}).get("lib_id")
                        if not got or got != x.get("lib_id"):
                            mismatch.append([key, q, got, x.get("lib_id")])
                    plan, data, _ = picker.bind(obj["components"])
                    if len(plan["components"]) > 64:
                        raise ValueError("too many components")
                    bound = True
                    reason = "ok"
            except (ValueError, KeyError, TypeError) as e:
                reason = str(e)[:180]
                if turn < 4:
                    trail = read(folder / f"planning_{turn + 1}/request.json")["messages"][-2:]
                    assert trail[0]["content"] == ans and reason in trail[1]["content"]
                    picker.messages.extend(trail)
            if status:
                failures.append(
                    dict(
                        **meta,
                        turn=turn,
                        finish=resp["finish_reason"],
                        reason=reason,
                        mismatch=json.dumps(mismatch),
                    )
                )
        assert bound == (not status), folder
    table(dest / "queries.csv", queries)
    table(dest / "failures.csv", failures)
    print(len(queries), len(failures), sum(bool(q["alternative"]) for q in queries))


if __name__ == "__main__":
    if "collect" in sys.argv:
        collect()
    if "review" in sys.argv:
        main()
