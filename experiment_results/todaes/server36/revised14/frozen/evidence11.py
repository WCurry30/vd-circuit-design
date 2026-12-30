"""Offline evidence index. The same attempt is counted once even when shared by multiple comparisons."""

import json, math, re, sqlite3, sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from r9_summary import read, write, load, compare
from diagnose11 import check_xml


def devices(d, i):
    f = d / f"attempt_{i}/normalization.json"
    if not f.exists():
        return []
    return [
        line.upper().split()
        for line in read(f)["normalized"].splitlines()
        if line.strip() and line.strip()[0].isalpha()
    ]


def number(s):
    x = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:E[+-]?\d+)?)([A-Z]*)", s)
    if not x:
        raise ValueError(s)
    k = x[2]
    return float(x[1]) * (
        1e6
        if k.startswith("MEG")
        else dict(T=1e12, G=1e9, K=1e3, M=1e-3, U=1e-6, N=1e-9, P=1e-12, F=1e-15).get(k[:1], 1)
    )


def reading(d, i):
    f = d / f"attempt_{i}/score.json"
    return read(f).get("measured") if f.exists() else None


def adoption(d, tid, i, plan, version):
    prior = devices(d, i - 1)
    rows = devices(d, i)
    h = read(d / "history.json")[i - 1]
    dest = d / f"generation_{i}"
    raw = read(dest / "response.json")
    msg = raw["choices"][0]["message"]["content"]
    try:
        msg = json.loads(msg).get("python", msg)
    except (ValueError, AttributeError):
        pass
    mark = re.search(r"(?im)^\s*[*#]\s*SIZE\s+(ACCEPT|REJECT|CONFLICT)\b", msg)

    def pins(row):
        return sorted(row[1:3])

    actual = []
    errs = []
    for p in plan["parts"]:
        [r] = [a for a in prior if a[0] == p["r"]]
        rr = [a for a in rows if a[0][0] == "R" and pins(a) == pins(r)]
        cc = [a for a in rows if a[0][0] == "C" and pins(a) == p["ports"]]
        if len(rr) != 1 or not math.isclose(number(rr[0][3]), p["ohm"], rel_tol=1e-6):
            errs.append("resistor")
        if len(cc) != 1:
            errs.append("endpoint_count")
        elif abs(number(cc[0][3]) / p["proposal"] - 1) > 0.05:
            errs.append("farads")
        actual.append(
            dict(ports=p["ports"], target=p["proposal"], matches=[(c[0], number(c[3])) for c in cc])
        )

    def amps(ds):
        return sorted(tuple(x[1:]) for x in ds if x[0].startswith("X"))

    short = any(x[0][0] == "X" and x[1] == x[2] for x in rows)
    return dict(
        version=version,
        trial_id=tid,
        arm=tid.split("/")[-1],
        attempt=i,
        response_id=raw["id"],
        kind=plan["kind"],
        declared=mark[1].upper() if mark else "UNDECLARED",
        adopted=int(not errs),
        difference=",".join(sorted(set(errs))),
        amp_changed=int(amps(rows) != amps(prior)),
        inputs_shorted=int(short),
        old_rail_alert=",".join(plan["check_rails"]),
        before=reading(d, i - 1),
        after=reading(d, i),
        passed=int(h["passed"]),
        parts=json.dumps(actual),
        token_input=raw["usage"]["prompt_tokens"],
    )


def main(root, out):
    out.mkdir()
    active = read(root / "selection.json")
    bias = read(root / "bias_selection.json")
    policy = read(root / "policy.json")
    source = read(root / "lineage.json")

    def idx(s):
        return {x["trial_id"]: x for x in load(root / s)}

    old = idx("previous/trials.csv")
    cur = idx("unified/trials.csv")
    assert old.keys() == cur.keys() == source.keys()
    arms = ["full", "pure", "feedback", "reuse", "equal_call"]
    bill = []
    proposals = []
    changes = []
    summary = []
    pairs = []
    contrast = []
    together = []
    raw = {}
    relations = []
    for version, sub, delivery in [
        ("template_only", old, idx("previous/delivery.csv")),
        ("r11", cur, idx("unified/delivery.csv")),
    ]:
        for a in arms:
            z = [x for x in sub.values() if x["arm"] == a]
            g = [x for x in delivery.values() if x["arm"] == a]
            assert len(z) == 60
            n = sum(int(x["effective"]) for x in z)
            cost = sum(float(x["cny"]) for x in z)
            summary.append(
                dict(
                    version=version,
                    arm=a,
                    n=len(z),
                    first=sum(int(x["first"]) for x in z),
                    effective=n,
                    filtered=sum(int(x["filtered"]) for x in z),
                    cost=round(cost, 8),
                    per_success=round(cost / n, 8),
                    **{
                        k: sum(int(x[k]) for x in g) if g else ""
                        for k in ["core", "strict", "complete_pass", "all_strict"]
                    },
                )
            )
        for a in ["pure", "feedback", "reuse", "equal_call"]:
            for group in ["all", "outside_changed_tasks"]:
                affected = {old[tid]["task"] for tid in active}
                z = [
                    dict(x, k=x["repeat"], t=x["task"])
                    for x in sub.values()
                    if x["arm"] in ("full", a) and (group == "all" or x["task"] not in affected)
                ]
                contrast.append(dict(version=version, group=group, **compare(z, "effective", a)))
    rates = {
        (p["coordinateDesc"].split()[-1].startswith("2点"), p["componentCode"]): float(
            p["realTimePriceCnyUnit"]
        )
        / 1000
        for p in read(root / "pricing.json")["model_prices"]
    }
    for tid, tr in sorted(cur.items()):
        assert tr["first"] == old[tid]["first"]
        if tr["arm"] == "full":
            key = tid[:-4]
            peer = key + "feedback"
            first = read(root / tid / "history.json")
            second = read(root / peer / "history.json")
            plan = read(root / tid / "plan.json") if (root / tid / "plan.json").exists() else {}
            pairs.append(
                dict(
                    trial_id=tid,
                    peer=peer,
                    task=tr["task"],
                    repeat=tr["repeat"],
                    before=int(old[tid]["effective"]) - int(old[peer]["effective"]),
                    after=int(tr["effective"]) - int(cur[peer]["effective"]),
                    full=tr["effective"],
                    feedback=cur[peer]["effective"],
                    first_full=tr["first"],
                    first_feedback=cur[peer]["first"],
                    full_failure=tr["failure"],
                    feedback_failure=cur[peer]["failure"],
                    requirement=read(root / "inputs/cases.json")[tr["task"]]["user_requirement"],
                    elaboration=plan.get("elaborated_requirement"),
                    components=json.dumps(plan.get("components", []), ensure_ascii=False),
                    full_draft=first[0]["deck"] if first else "",
                    full_final=first[-1]["deck"] if first else "",
                    ac_draft=second[0]["deck"] if second else "",
                    ac_final=second[-1]["deck"] if second else "",
                )
            )
        if tid not in active:
            continue
        sel = active[tid]
        i = sel["start"]
        base = root / "baseline" / tid
        for v, d in [("template_only", base), ("r11", root / tid)] + (
            [("bias", root / "bias" / Path(tid).relative_to("main"))] if tid in bias else []
        ):
            h = read(d / "history.json")
            assert len(h) <= 3 and not any(x["passed"] for x in h[:-1])
            assert [x["deck"] for x in h[: i - 1]] == [
                x["deck"] for x in read(base / "history.json")[: i - 1]
            ]
            for f in sorted(d.glob("*/response.json")):
                u = f.parent
                data = read(f)
                rid = data["id"]
                req = read(u / "request.json")
                meter = read(u / "meter.json")
                usage = data["usage"]
                slot = u.name
                previous = base / slot
                if v != "template_only" and (slot.startswith("planning") or meter["ordinal"] < i):
                    assert all(
                        read(u / j) == read(previous / j)
                        for j in ("request.json", "response.json", "meter.json")
                    )
                assert (
                    meter["seed"] == req["seed"]
                    and meter["model"] == req["model"] == data["model"] == policy["model"]
                )
                r = dict(
                    response_id=rid,
                    request=json.dumps(req, ensure_ascii=False),
                    response=json.dumps(data, ensure_ascii=False),
                )
                assert raw.setdefault(rid, r) == r
                relations.append(
                    dict(version=v, trial_id=tid, slot=slot, response_id=rid, path=str(u.relative_to(root)))
                )
                if v != "template_only" and not read(u / "origin.json")["reused"]:
                    assert slot.startswith("generation") and i <= meter["ordinal"] <= 3
                    assert not (previous / "request.json").exists() or req != read(previous / "request.json")
                    assert [meter[k] for k in ["input", "output", "cached", "tokens"]] == [
                        usage[k]
                        for k in [
                            "prompt_tokens",
                            "completion_tokens",
                            "prompt_cache_hit_tokens",
                            "total_tokens",
                        ]
                    ]
                    night = (
                        2
                        <= datetime.fromtimestamp(meter["created"], tz=timezone(timedelta(hours=8))).hour
                        < 8
                    )
                    a, b, c = [
                        rates[night, k] for k in ("input-tokens", "output-tokens", "cached-input-tokens")
                    ]
                    fee = round(
                        (meter["input"] - meter["cached"]) * a + meter["output"] * b + meter["cached"] * c, 8
                    )
                    bill.append(
                        dict(
                            version=v,
                            trial_id=tid,
                            slot=slot,
                            response_id=rid,
                            tokens=meter["tokens"],
                            estimated_cny=fee,
                        )
                    )
            rec = read(d / "result.json")
            assert rec["passed"] == h[-1]["passed"]
            changes.append(
                dict(
                    trial_id=tid,
                    version=v,
                    arm=tr["arm"],
                    kind=sel["reason"],
                    start=i,
                    prior_pass=int(old[tid]["effective"]),
                    next_pass=int(h[i - 1]["passed"]),
                    effective=int(rec["effective"]),
                    length=len(h),
                    last_measured=reading(d, len(h)),
                    events=sum(len(z.get("events", [])) for z in h),
                )
            )
            for j in range(i, len(h) + 1):
                path = d / f"generation_{j}/action.json"
                p = read(path)["plan"] if path.exists() else None
                if j == i:
                    if v == "r11":
                        assert p == sel["plan"]
                    p = sel["plan"]
                if p:
                    proposals.append(adoption(d, tid, j, p, v))
    assert len(bill) == len(set(r["response_id"] for r in bill)) <= policy["total_max"]
    assert {r["response_id"] for r in bill if r["version"] == "r11"} == {
        r["response_id"] for r in load(root / "unified/calls.csv") if r["source"] != "historic"
    }
    for row in load(root / "physical/jobs.csv"):
        d = root / "physical" / row["pinout"] / row["trial_id"]
        check_xml(d)
        for ref, pins, device in read(d / "projection.json")["devices"]:
            if device != "2N2222":
                continue
            uid = pins[0].split(":")[0]
            assert pins == [uid + ":" + str(row["pinout"].index(role) + 1) for role in "CBE"]
            assert read(d / "symbols.json")[uid]["lib_id"] == row["lib"]
    for t in sorted({x["task"] for x in pairs}):
        z = [x for x in pairs if x["task"] == t]
        together.append(
            dict(
                task=t,
                **{
                    k: sum(int(x[k]) for x in z)
                    for k in ("first_full", "first_feedback", "full", "feedback", "before", "after")
                },
                wins=sum(x["after"] == 1 for x in z),
                losses=sum(x["after"] == -1 for x in z),
            )
        )
    tables = {
        "versions": summary,
        "pairs": pairs,
        "by_task": together,
        "contrasts": contrast,
        "repairs": changes,
        "observed": proposals,
        "paid": bill,
        "paths": relations,
    }
    db = sqlite3.connect(out / "comparison.sqlite")
    for name, data in list(tables.items()) + [("raw", list(raw.values()))]:
        if name != "raw":
            write(out / (name + ".csv"), data)
        keys = list(data[0])
        cols = ",".join('"%s"' % k for k in keys)
        db.execute(f"CREATE TABLE {name} ({cols})")
        db.executemany(
            f"INSERT INTO {name} VALUES ({','.join('?' for _ in keys)})", [list(row.values()) for row in data]
        )
    db.execute("CREATE UNIQUE INDEX rid ON raw(response_id)")
    db.execute("CREATE UNIQUE INDEX slot ON paths(version,trial_id,slot)")
    db.execute("CREATE UNIQUE INDEX invoice ON paid(response_id)")
    db.commit()
    db.close()
    for v in ("r11", "bias"):
        group = [x for x in bill if x["version"] == v]
        print(
            v, len(group), round(sum(x["estimated_cny"] for x in group), 8), sum(x["tokens"] for x in group)
        )
    for v in ("template_only", "r11", "bias"):
        group = [r for r in proposals if r["version"] == v and r["attempt"] == active[r["trial_id"]]["start"]]
        print(
            v,
            "first eligible",
            len(group),
            "match",
            sum(r["adopted"] for r in group),
            "pass",
            sum(r["passed"] for r in group),
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
