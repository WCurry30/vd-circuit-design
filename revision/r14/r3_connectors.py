from r2_board_bound import binding, convert, deliver
from r2_common import BOARD, R2, parse, table
from r3_symbols import R3, Catalog, read, save


def run():
    cat = Catalog()
    data = []
    for f in sorted((R2 / "paired").glob("*/full/plan.json")):
        plan = read(f)
        old = read(f.parent / "retrieved.json")
        new = cat.parts(plan)
        for c in plan["components"]:
            k = c["uid"]
            data.append(
                dict(
                    task=f.parents[1].name,
                    uid=k,
                    query=c["search_query"],
                    old=(old[k] or {}).get("lib_id"),
                    new=(new[k] or {}).get("lib_id"),
                )
            )
            if k == "J1" and f.parents[1].name == "eda_005":
                assert new[k] and len(new[k]["pins"]) == 2
    assert (
        cat.lookup(dict(search_query="Connector", parameters=dict(pins=2, package="Connector_01x03")))
        is None
    )
    src = R2 / "board_bound" / BOARD / "full"
    parts = cat.parts(read(src / "plan.json"))
    refs = binding(parts)
    work = R3 / "highpass"
    work.mkdir()
    save(work / "parts.json", parts)
    path = sorted(src.glob("generation_*/response.json"))[-1]
    wire = parse(read(path)["choices"][0]["message"]["content"])
    res = deliver(path, convert(wire, read(work / "parts.json"), refs), work)
    assert res["passed"]
    print(res)
    table(R3 / "highpass.csv", [res])
    table(R3 / "lookup_final.csv", data)


if __name__ == "__main__":
    run()
