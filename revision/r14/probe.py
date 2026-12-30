from pathlib import Path
import csv, json, re, sys
from collections import Counter
from upgrade import loop_notes


def load(p):
    with p.open(encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("scope", "main") == "main"]


def save(p, x):
    with p.open("x") as f:
        json.dump(x, f, indent=2, ensure_ascii=False)


def write(p, rows):
    with p.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def read(p):
    return json.loads(p.read_text())


def rows(deck):
    return [x.upper().split() for x in deck.splitlines() if x.strip() and x.strip()[0].isalpha()]


def main(src, out):
    ts = load(src / "unified/trials.csv")
    assert len(ts) == 300
    cases = read(src / "inputs/cases.json")
    assert len(cases) == 20
    att = load(src / "unified/attempts.csv")
    assert len(att) == 625
    tags = {x["trial_id"]: x for x in load(src / "diagnostics/terminal.csv")}
    inspected = []
    selected = {}
    details = {}
    roles = []
    for r in ts:
        tid = r["trial_id"]
        folder = src / tid
        a = r["arm"]
        t = r["task"]
        k = r["repeat"]
        req = cases[t]["user_requirement"]
        h = read(folder / "history.json")
        aa = [x for x in att if x["trial_id"] == tid]
        assert len(h) == len(aa) == int(r["generations"])
        assert not any(x["passed"] for x in h[:-1]) and (not h or h[-1]["passed"] or len(h) == 3)
        system = read(folder / "generation_1/request.json")["messages"][0]["content"] if h else ""
        stage = ""
        reason = ""
        deck = []
        marks = []
        if "Selected topology from the visible requirement: sallen_key" in system:
            assert "C1 N1 0 <calculate>" in system and "C2 N2 OUT <calculate>" in system
            stage = 1
            reason = "template"
        for i, x in enumerate(aa, 1):
            rr = rows(x["normalized"])
            deck.append(sorted(rr))
            mark = loop_notes(rr, req)
            if i < len(aa) and a != "equal_call" and mark and not stage:
                stage = i + 1
                reason = "loop"
            marks.append(",".join(mark))
            inspected.append(
                dict(
                    trial_id=tid,
                    n=i,
                    notes=json.dumps(mark),
                    passed=x["passed"],
                    duplicate=int(i > 1 and deck[-1] == deck[-2] and bool(rr)),
                )
            )
        if stage:
            selected[tid] = dict(start=stage, reason=reason)
        details[tid] = dict(
            trial_id=tid,
            n=len(h),
            effective=int(r["effective"]),
            first=int(r["first"]),
            first_deck=aa[0]["normalized"] if h else "",
            final_deck=aa[-1]["normalized"] if h else "",
            final_category=tags[tid]["result"],
            last_detail=tags[tid]["detail"],
            prep=r["prep"],
            gen_tokens=r["gen_tokens"],
            cost=r["cny"],
            early_repeat=int(any(u == v and u for u, v in zip(deck, deck[1:]))),
            flags="|".join(marks),
            first_change=stage,
            reason=reason,
        )
    pairs = []
    bytask = []
    for t, c in sorted(cases.items()):
        group = []
        for k in ["1", "2", "3"]:
            folder = src / "main" / k / t / "full"
            f = details[f"main/{k}/{t}/full"]
            b = details[f"main/{k}/{t}/feedback"]
            plan = read(folder / "plan.json") if (folder / "plan.json").exists() else {}
            elab = (
                plan.get("elaborated_requirement", "")
                .split("Shared public interface:")[0]
                .split("Planner elaboration:")[-1]
                .strip()
            )
            group.append(
                dict(
                    task=t,
                    repeat=k,
                    outcome=["neither", "feedback_only", "full_only", "both"][
                        2 * f["effective"] + b["effective"]
                    ],
                    requirement=c["user_requirement"],
                    planner=elab,
                    planned_components=json.dumps(plan.get("components", []), ensure_ascii=False),
                    **{a + "_" + j: y for a, obj in [("full", f), ("ac", b)] for j, y in obj.items()},
                )
            )
        pairs.extend(group)
        counts = Counter(x["outcome"] for x in group)
        bytask.append(
            dict(
                task=t,
                **{a: counts[a] for a in ("both", "full_only", "feedback_only", "neither")},
                **{
                    a + "_" + v: sum(x[a + "_" + v] for x in group)
                    for a in ("full", "ac")
                    for v in ("first", "effective", "early_repeat", "n")
                },
                full_fail="|".join(x["full_final_category"] for x in group),
                ac_fail="|".join(x["ac_final_category"] for x in group),
            )
        )
    for x in load(src / "unified/delivery.csv"):
        level = next(
            (
                k
                for k, test in [
                    ("electrical", not int(x["effective"])),
                    ("blocked", not int(x["core"])),
                    ("generic", not int(x["strict"])),
                    ("lookup", not int(x["complete"])),
                ]
                if test
            ),
            "ok",
        )
        roles.append(
            dict(
                trial_id=x["trial_id"],
                arm=x["arm"],
                level=level,
                missing=x["missing"],
                binding=x["binding"],
                issues=x["issues"],
                electric=x["effective"],
                complete_pass=x["complete_pass"],
                core=x["core"],
                strict=x["strict"],
                all_strict=x["all_strict"],
            )
        )
    gaps = load(src / "diagnostics/gaps.csv")
    assert len(gaps) == 9
    for r in gaps:
        d = next(x for x in roles if x["trial_id"] == r["trial_id"])
        r.update(terminal_stage=d["level"], all_strict=d["all_strict"])
    for key, data in [
        ("pairs", pairs),
        ("by_task", bytask),
        ("observations", inspected),
        ("gates", roles),
        ("prior_gaps", gaps),
    ]:
        write(out / (key + ".csv"), data)
    print("pairs", Counter(x["outcome"] for x in pairs))
    print(
        "exclusive loss", Counter(x["full_final_category"] for x in pairs if x["outcome"] == "feedback_only")
    )
    print("gate", Counter((x["arm"], x["level"]) for x in roles))
    print("flagged on passed", sum(bool(json.loads(x["notes"])) and int(x["passed"]) for x in inspected))
    print(
        "scope",
        Counter((v["reason"], k.split("/")[-1]) for k, v in selected.items()),
        "max",
        sum(4 - v["start"] for v in selected.values()),
    )
    save(out / "selection.json", selected)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
