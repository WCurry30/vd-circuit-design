from r8_run import OUT, read, save, CASES
from r9_summary import load, write
from repair import update
from collections import Counter

root = OUT / "revised11"
base = OUT / "revised10"


def main():
    source = {
        r["trial_id"]: r["origin"]
        for r in load(base / "slices/lineage.csv")
        if r["version"] == "template_only"
    }
    assert len(source) == 300 and set(source.values()) == {"revised9", "revised10"}
    save(root / "lineage.json", source)
    audit = []
    for group in ("bias", "main"):
        selected = {}
        for tid, old in source.items():
            _, k, t, arm = tid.split("/")
            if arm == "equal_call":
                continue
            d = OUT / old / tid
            case = CASES[t]
            for n in (2, 3):
                gen = d / f"generation_{n}"
                norm = d / f"attempt_{n - 1}/normalization.json"
                if not (gen / "request.json").exists() or not norm.exists():
                    continue
                diag = gen / "diagnostics.json"
                notes = read(diag) if diag.exists() else {}
                changed, ev = update(
                    read(norm)["normalized"],
                    case["user_requirement"],
                    case["targets"],
                    notes,
                    group == "bias",
                )
                if group == "main":
                    audit.append(
                        dict(
                            trial_id=tid,
                            n=n,
                            removed=",".join(ev["dropped"]),
                            retained=",".join(j for j in changed if j.startswith("bias_")),
                            old_rc=int("rc" in notes),
                            proposal=ev["plan"]["kind"] if ev["plan"] else "",
                        )
                    )
                if changed != notes:
                    reason = ev["plan"]["kind"] if ev["plan"] else "bias"
                    selected.setdefault(tid, dict(start=n, reason=reason, **ev))
        cap = sum(4 - v["start"] for v in selected.values())
        print(group, len(selected), cap, Counter(v["reason"] for v in selected.values()))
        assert 0 < cap <= 40
        save(root / ("bias_selection.json" if group == "bias" else "selection.json"), selected)
    write(root / "screen.csv", audit)
    save(root / "pricing.json", read(base / "pricing.json"))


if __name__ == "__main__":
    main()
