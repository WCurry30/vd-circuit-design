from check14 import ROOT, OUT, read, save, write, CASES
from transfer14 import SCOPES
from specs14 import suite
from r2_common import score2
from r8_run import LIMITS, REQUEST
from revised_delivery import metrics
from pilot_revised import _normalize_circuit_type, public_target
import sys, random, re, json, difflib


def signature(c):
    def norm(x):
        if isinstance(x, (int, float)):
            return float(x)
        if isinstance(x, dict):
            return {k: norm(v) for k, v in x.items()}
        if isinstance(x, list):
            return list(map(norm, x))
        return x

    return sorted(json.dumps(norm(x), sort_keys=True) for x in c["checks"])


def words(c):
    return re.findall("[a-z0-9]+", c["user_requirement"].lower())


def build(name):
    dest = ROOT / name
    dest.mkdir()
    seen = {
        **CASES,
        **read(OUT / "revised5/new_cases.json"),
        **read(OUT / "revised9/qualify/requirements.json"),
        **read(OUT / "revised13/qualify/requirements.json"),
    }
    assert len(seen) == 44 and not set(SCOPES) & {v["topology"] for v in seen.values()}
    pairs = []
    controls = []
    sources = []
    items = {}
    for case, book, location, decks in suite(CASES):
        t = case["id"]
        kind = case["topology"]
        tests = case["checks"]
        req = case["user_requirement"]
        public_target(case)
        for key, other in {**seen, **items}.items():
            a, b = words(case), words(other)
            s1, s2 = signature(case), signature(other)
            assert a != b and s1 != s2
            pairs.append(
                dict(
                    task=t,
                    other=key,
                    same_topology=int(kind == other["topology"]),
                    check_overlap=len(set(s1) & set(s2)),
                    exact_checks=0,
                    exact_text=0,
                    token_similarity=round(difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 5),
                )
            )
        items[t] = case
        sources.append(
            dict(
                task=t,
                parent="",
                topology=kind,
                stratum=kind,
                reference=book + " " + location,
                url="https://www.dissidents.com/resources/" + book + ".pdf",
                conditions=len(tests),
                route=_normalize_circuit_type(req, "amplifier"),
                request=req,
            )
        )
        for typ, text in zip(("positive", "value_error", "wiring_error"), decks):
            d = dest / t / typ
            ev = score2(text, case, d)
            (d / "control.cir").write_text(text)
            joint = d / "evaluation/joint_evaluation.json"
            structure = joint.exists() and all(read(joint)["structure"].values())
            numerical = joint.exists() and read(joint)["numerical"]["passed"]
            ok = (
                joint.exists()
                and ev["passed"] == (typ == "positive")
                and structure == (typ != "wiring_error")
                and (typ != "value_error" or not numerical)
            )
            row = dict(
                task=t,
                control=typ,
                conditions=len(tests),
                passed=ev["passed"],
                structure=structure,
                numerical=numerical,
                ok=ok,
                results=metrics(d / "evaluation"),
                detail=ev.get("detail", ""),
            )
            controls.append(row)
            if not ok:
                print(t, typ, structure, numerical, row["results"], str(row["detail"])[:170])
    for n, rows in [("controls", controls), ("sources", sources), ("dedup", pairs)]:
        write(dest / (n + ".csv"), rows)
    assert len(pairs) == 485 and all(c["ok"] for c in controls)
    save(dest / "requirements.json", items)
    save(dest / "scopes.json", SCOPES)
    rng = random.Random(140479)
    p = dict(
        tasks=list(items),
        orders={t: rng.sample(list(LIMITS), len(LIMITS)) for t in items},
        seeds={t: 34140001 + i * 10 for i, t in enumerate(items)},
        origins={t: [] for t in items},
        control_offset={t: 5 for t in items},
        cap=len(items) * sum(map(sum, LIMITS.values())),
        limits=LIMITS,
        model=REQUEST,
    )
    save(
        dest / "protocol.json",
        dict(
            model=REQUEST,
            blocks={"1": p},
            design="Five held circuit topologies, two specifications each. Descriptive out-of-topology transfer using existing broad domains and expert routes. No new generator code, prompts, mappings or calculators for these topologies. Public acceptance descriptions, fixtures and wiring predicates are new. Shared .probe clean-up and reject duplicate instance references. One fresh first run per task and arm, include all failures, same 3-generation cap, stop independently on joint acceptance. Full and independent share preparation, charge standalone and deduplicate net spend. Report effective (exclude reference-only recoveries), raw, extra interface exclusion, KiCad core and strict for Full/Pure. Five topology clusters for exploratory sign flips, not ten independent families. Lock all ten regardless of outcomes. No post-run tuning.",
        ),
    )
    print("Qualified", len(items), sum(x["conditions"] for x in sources), p["cap"])


if __name__ == "__main__":
    build(sys.argv[1])
