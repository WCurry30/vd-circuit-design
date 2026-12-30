"""Archive the fixed-pool lookup outputs for dependency-free verification of R3.1."""

from r8_choice import CH, ROOT, read, save, GuardedCatalog, covered
from statistics import mean
import csv


def main():
    cat = GuardedCatalog()
    answers = {}
    with (CH / "cases.csv").open(encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            src = read(ROOT / "inputs" / (r["t"] + ".json"))
            pair = []
            for c, key in zip(src["pool"]["candidates"][:2], ["first", "second"]):
                parts = [cat.lookup(q) for q in c["data"]["components"]]
                ids = [v["lib_id"] if v else None for v in parts]
                hits = [covered(g, [v for v in parts if v]) for g in src["gold"]]
                assert mean(hits) == float(r[key])
                pair.append(dict(ids=ids, hits=hits))
            answers[r["t"]] = pair
    assert len(answers) == 50
    save(ROOT / "inputs/lookup.json", answers)
    print("verified", len(answers))


if __name__ == "__main__":
    main()
