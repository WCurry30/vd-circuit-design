from r6_run import Catalog, R6, CASES, read, protocol
from r6_feedback import diagnose
from r2_common import table
from r6c_paths import path_notes
from r2_common import statements


def run():
    root = R6.parent / "candidate"
    src = R6 / "medium"
    cat = Catalog()
    hits = []
    lookup = []
    count = 0
    passed = 0
    for q, p, expected in [
        ("PowerSymbol:-5V", {}, "-5V"),
        ("PowerSymbol:-VCC", {}, None),
        ("PowerSymbol:+5V", dict(net_name="VEE_5V"), None),
        ("power_symbol", dict(net_name="VEE_+5V"), None),
        ("PowerSymbol", dict(net_name="VCC_9V", voltage="12V"), None),
    ]:
        assert (cat.lookup(dict(search_query=q, parameters=p)) or {}).get("lib_id") == expected
    for t in protocol("medium")["tasks"]:
        case = CASES[t]
        for a in protocol("medium")["arms"]:
            folder = src / t / a
            if a in ("full", "pure") and (folder / "plan.json").exists():
                old = read(folder / "retrieved.json")
                for item in read(folder / "plan.json")["components"]:
                    before = (old[item["uid"]] or {}).get("lib_id")
                    after = (cat.lookup(item) or {}).get("lib_id")
                    if before != after:
                        lookup.append(dict(task=t, arm=a, uid=item["uid"], before=before, after=after))
            for f in sorted(folder.glob("attempt_*/normalization.json")):
                text = read(f)["normalized"]
                ev = read(f.parent / "score.json")
                count += 1
                passed += int(ev["passed"])
                try:
                    s = statements(text)
                except ValueError:
                    continue
                notes = path_notes(s, case)
                all_notes = diagnose(text, case, folder)
                assert set(notes) <= set(all_notes)
                if notes:
                    hits.append(
                        dict(
                            task=t,
                            arm=a,
                            attempt=f.parent.name,
                            codes=" ".join(notes),
                            passed=ev["passed"],
                        )
                    )
    for f in sorted((R6.parent / "isolate").glob("*/*/normalization.json")):
        t = f.parent.parent.name
        notes = diagnose(read(f)["normalized"], CASES[t], root)
        print(t, f.parent.name, list(notes))
        assert bool(notes) == (f.parent.name != "11")
    table(root / "diagnostics.csv", hits)
    table(root / "lookup.csv", lookup)
    print(count, passed, len(hits), len(lookup))
    assert not any(h["passed"] for h in hits)
    print("PASS")


if __name__ == "__main__":
    run()
