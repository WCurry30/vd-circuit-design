"""Post-run checks and explicitly exploratory fixed-deck sensitivity. Never update live scores."""

from collections import Counter
import ast, re, json
from r7_run import R7, SRC, read, save, CASES, netlist_engine, score2, statements, equivalent
from r7_audit import load
from r2_common import table
from paired_stats import bootstrap

OUT = R7 / "checks"


def ledger():
    seen = set()
    costs = []
    summaries = []
    replayed = 0
    for stage in ("paths", "continuation", "text", "repeat1", "repeat2"):
        root = R7 / stage
        aud = root if stage == "continuation" else root / "audit"
        info = read(aud / "report.json")
        calls = load(aud / "calls.csv")
        bill = info.get("actual", info)
        assert (
            len(calls) == bill["calls"] and abs(sum(float(r["cny"]) for r in calls) - bill["cny"]) < 1e-8
        )
        for r in calls:
            folder = root / r["condition"] / r["path"]
            response = read(folder / "response.json")
            assert response["id"] not in seen and r["live"] == "True"
            seen.add(response["id"])
            if stage == "continuation":
                work = folder.parent
                t = r["task"]
                arm = r["arm"]
                mode = r["condition"]
                assert read(folder / "request.json") == read(
                    root / "inputs" / mode / t / arm / "expected.json"
                )
                h = read(work / "history.json")
                assert (
                    len(h) == 3
                    and h[1]["deck"] == read(R7 / "paths" / mode / t / arm / "history.json")[-1]["deck"]
                )
                ev = score2(h[-1]["deck"], CASES[t], OUT / "continuation" / mode / t / arm)
                assert ev["passed"] == h[-1]["passed"] and ev.get("measured") == read(
                    work / "attempt_1/score.json"
                ).get("measured")
                replayed += 1
        replayed += info.get("resimulated", 0)
        for mode in sorted(set(c["condition"] for c in calls)):
            group = [r for r in calls if r["condition"] == mode]

            def total(k):
                return sum(int(r[k]) for r in group)

            costs.append(
                dict(
                    stage=stage,
                    mode=mode,
                    requests=len(group),
                    tokens=total("tokens"),
                    input=total("input"),
                    cached=total("cached"),
                    cache_share=total("cached") / total("input"),
                    cny=round(sum(float(r["cny"]) for r in group), 8),
                    nocache=round(sum(float(r["nocache"]) for r in group), 8),
                )
            )
        if stage not in ("paths", "continuation"):
            for s in load(aud / "summary.csv"):
                summaries.append(
                    dict(
                        stage=stage,
                        **s,
                        nocache_per_success=float(s["nocache"]) / int(s["effective"]),
                        prep_share=float(s["prep"]) / float(s["cny"]),
                    )
                )
    assert len(seen) == len(list(R7.rglob("response.json")))
    table(OUT / "bills.csv", costs)
    table(OUT / "comparisons.csv", summaries)
    return dict(
        calls=len(seen),
        tokens=sum(r["tokens"] for r in costs),
        estimated_cny=round(sum(r["cny"] for r in costs), 8),
        resimulated=replayed,
    )


def probe(text, case):
    # A missing VCC port may use a numeric net attached to a unique independent supply.
    if case["checks"][0]["nodes"]["input"] != "VCC":
        return None
    devs = statements(text)
    vs = [d for d in devs if d[0].startswith("V") and d[2] == "0" and d[1].isdigit() and d[1] != "0"]
    if len(vs) != 1 or any("VCC" in d[1:3] for d in devs):
        return None
    node = vs[0][1]
    rows = []
    for line in text.splitlines():
        d = line.split()
        if not d or d[0][0] in "*.":
            rows.append(line)
            continue
        n = {"Q": 3, "X": 5, "M": 4}.get(d[0][0].upper(), 2)
        if "VCC" in [s.upper() for s in d[1 : n + 1]]:
            return None
        d[1 : n + 1] = ["VCC" if s == node else s for s in d[1 : n + 1]]
        rows.append(" ".join(d))
    amended = "\n".join(rows)
    assert equivalent(text, amended) == ({node: "VCC"}, {})
    return amended


def devices(text):
    return Counter(
        " ".join(s.upper().split())
        for s in text.splitlines()
        if re.match(r"(?i)^\s*[RCLDQMXVI]\S*\s+", s)
    )


def diagnostic():
    log = []
    swaps = []
    pairs = []
    first = []
    for stage in ("text", "repeat1", "repeat2"):
        root = R7 / stage
        records = load(root / "audit/trials.csv")
        for tr in records:
            mode, t, arm = tr["condition"], tr["task"], tr["arm"]
            f = root / mode / t / arm
            case = CASES[t]
            h = read(f / "history.json")
            isfilter = read(f / "plan.json")["circuit_type"] == "filter"
            for n, x in enumerate(h, 1):
                raw = read(f / f"generation_{n}/response.json")["choices"][0]["message"]["content"]
                extracted = netlist_engine.extract_spice_deck(raw)
                a = devices(extracted)
                b = devices(x["deck"])
                log.append(
                    dict(
                        stage=stage,
                        t=t,
                        mode=mode,
                        n=n,
                        filter=isfilter,
                        removed=list((a - b).elements()),
                        added=list((b - a).elements()),
                        different=a != b,
                    )
                )
            if stage == "text":
                continue
            if mode == "full":
                other = next(z for z in records if z["task"] == t and z["condition"] == "pure")
                pairs.append((t, 100 * (int(tr["effective"]) - int(other["effective"]))))
                first.append((t, 100 * (int(tr["first"]) - int(other["first"]))))
            if tr["effective"] == "1":
                continue
            text = h[-1]["deck"]
            test = probe(text, case)
            label = "numeric supply port" if test else ""
            if re.search(r"(?mi)^Constant-current LED sink:", text):
                test = re.sub(r"(?mi)^Constant-current LED sink:", r"* Constant-current LED sink:", text)
                label = "comment title"
            ev = score2(test, case, OUT / "diagnosis" / stage / mode / t) if test else {}
            swaps.append(
                dict(
                    stage=stage,
                    t=t,
                    mode=mode,
                    observed=tr["reason"].splitlines()[0],
                    diagnosis=label,
                    after=ev.get("passed"),
                    measured=ev.get("measured"),
                    normalized_ref=read(OUT / "diagnosis" / stage / mode / t / "normalization.json")[
                        "renamed"
                    ]
                    if test
                    else {},
                    after_reason=(ev.get("detail") or "")[:120],
                )
            )
    table(OUT / "cleanup.csv", log)
    table(OUT / "failures.csv", swaps)
    return dict(
        filter_generations=sum(x["filter"] for x in log),
        filter_changes=sum(x["filter"] and x["different"] for x in log),
        changed=sum(x["different"] for x in log),
        checked=len(log),
        effective=bootstrap(pairs),
        first=bootstrap(first),
    )


def reuse():
    cases = []
    for f in sorted(SRC.glob("eda_*/reuse/history.json")):
        for i, r in enumerate(read(f), 1):
            if "NameError: name 'circuit' is not defined" not in (r.get("feedback") or ""):
                continue
            g = f.parent / f"generation_{i}"
            raw = read(g / "response.json")["choices"][0]["message"]["content"]
            code = json.loads(raw)["python"]
            tree = ast.parse(code)
            assert not any(
                isinstance(x, ast.Name) and x.id == "circuit" and isinstance(x.ctx, ast.Store)
                for x in ast.walk(tree)
            )
            cases.append(
                dict(
                    t=f.parent.parent.name,
                    attempt=i,
                    first_line=code.splitlines()[0],
                    missing_instance=True,
                    prompt_mentions_class="Circuit and PySpice units are preloaded"
                    in str(read(g / "request.json")["messages"]),
                )
            )
    table(OUT / "reuse.csv", cases)
    return len(cases)


if __name__ == "__main__":
    OUT.mkdir()
    report = ledger()
    report.update(diagnostic(), reuse_missing_instance=reuse())
    report["gate"] = {k: read(R7 / k / "audit/report.json")["release"] for k in ("repeat1", "repeat2")}
    report["scope"] = (
        "Development only. Counts exclude all offline probes. The same eight tasks are paired across two seeds. Use physical_v2, which excludes 0 V reference from supply voltages. Budget estimates use archived rates and metered cache hits."
    )
    save(OUT / "index.json", report)
    print(report)
