"""Compare two vs three ranked candidates on the same saved candidate pools."""

from statistics import mean

from paired_stats import bootstrap, rows
from r2_common import ROOT, json, read, save, table
from r3_symbols import R3, Catalog, query
from revised_catalog import covered


def run():
    catalog = Catalog()
    details = []
    summaries = []
    queries = {}
    for x in rows("revised1/component_rows.csv"):
        if x["arm"] != "full":
            continue
        path = ROOT / x["source"]
        obj = read(path.parent / "candidates.json")
        gold = read(path)["golden_components"]
        valid = [p for p in obj["candidates"] if p["data"]]
        assert max(valid, key=lambda p: p["score"])["index"] == int(x["selected"])
        calls = [read(p) for p in sorted(path.parent.glob("calls/*/response.json"))]
        assert len(calls) == 4
        expected = [obj["summary"]] + [
            v["raw"] for v in sorted(obj["candidates"], key=lambda z: z["index"])
        ]
        assert all(
            z["choices"][0]["message"]["content"].strip() == text.strip()
            for z, text in zip(calls, expected)
        ), path
        tokens = [z["usage"]["total_tokens"] for z in calls]
        out = dict(
            tokens3=sum(tokens),
            tokens2=sum(tokens[:3]),
            model=x["model"],
            task=x["task"],
            layer=x["layer"],
            archive=x["source"],
        )
        for count in (3, 2):
            pool = [p for p in valid if p["index"] < count]
            best = max(pool, key=lambda p: p["score"]) if pool else None
            parts = []
            missing = []
            for c in best["data"]["components"] if best else []:
                q = query(c)
                v = catalog.lookup(c)
                queries[q or "<conflict>"] = (v or {}).get("lib_id")
                if v:
                    parts.append(v)
                else:
                    missing.append(c["search_query"])
            out[f"choice{count}"] = best["index"] if best else None
            out[f"recall{count}"] = mean(int(covered(g, parts)) for g in gold)
            out[f"missing{count}"] = json.dumps(missing, ensure_ascii=False)
        details.append(out)
    assert len(details) == 300
    for layer in ("board", "electrical"):
        sub = [x for x in details if x["layer"] == layer]
        for k in (3, 2):
            summaries.append(
                dict(
                    layer=layer,
                    k=k,
                    planning_tokens=sum(x["tokens" + str(k)] for x in sub),
                    recall_pct=100 * mean(x["recall" + str(k)] for x in sub),
                    changed=sum(x["choice" + str(k)] != x["choice3"] for x in sub),
                    **bootstrap([(x["task"], 100 * (x["recall" + str(k)] - x["recall3"])) for x in sub]),
                )
            )
    table(R3 / "choices.csv", details)
    table(R3 / "choices_summary.csv", summaries)
    save(R3 / "lookup_ids.json", queries)
    print("done", len(details), len(queries))


if __name__ == "__main__":
    run()
