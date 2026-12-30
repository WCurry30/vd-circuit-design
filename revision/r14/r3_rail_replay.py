"""Offline follow-up to the frozen R3 pilot. Keeps signed names restricted to symbol lookup."""

import json

from archive import deck, trials
from paired_stats import rows
from r2_common import CASES, R1, table
from r3_symbols import R3, SignedCatalog, bindings_for, deliver, read, save
from revised_delivery import metrics

OUT = R3 / "signed_replay"


def check_history(cat):
    old = {(x["model"], x["task"], int(x["repeat"])): x for x in rows("revised1/roundtrip.csv")}
    amps = {(x["model"], x["task"], int(x["repeat"])) for x in rows("revised1/opamps.csv")}
    records = []
    for (m, t, r, a), src, j, end in trials():
        if a != "full" or (m, t, r) not in amps:
            continue
        idx = old[m, t, r]
        base = R1 / "micro_units" / m / t / str(r) / "normalized"
        reason = idx["reason"]
        before = json.loads(idx["before_xml"])
        after = []
        ground = 0
        dest = OUT / "history" / m / t / str(r)
        if idx["status"] == "pass" or base.exists():
            text = (base / "input.cir").read_text() if base.exists() else deck(src, end)
            after = deliver(
                text,
                read(src / "retrieved.json"),
                read(src / "component_bindings.json"),
                CASES[t],
                dest,
                cat,
            )
            assert (
                len(before) == len(after) > 0 and max(abs(x - y) for x, y in zip(before, after)) < 1e-6
            )
            spec = read(dest / "projection.json")
            ground = sum(v == "0" and k.endswith((":3", ":5")) for k, v in spec["nets"].items())
            reason = "normalized micro unit" if base.exists() else ""
        records.append(
            dict(
                model=m,
                task=t,
                repeat=r,
                status="xml_pass" if after else "blocked",
                reason=reason,
                ground=ground,
                before=before,
                after=after,
            )
        )
    assert len(records) == 105 and sum(x["ground"] for x in records) == 35
    table(OUT / "history.csv", records)


def check_current(cat):
    rows_out = []
    xml = []
    for path in sorted((R3 / "paired").glob("*/*/plan.json")):
        src = path.parent
        t = src.parent.name
        a = src.name
        plan = read(path)
        parts = cat.parts(plan)
        old = read(src / "retrieved.json")
        bindings = bindings_for(plan["components"], parts)
        dst = OUT / t / a
        save(dst / "retrieved.json", parts)
        save(dst / "bindings.json", bindings)
        history = read(src / "history.json")
        score = read(src / "result.json")
        passed = score["effective"]
        for c in plan["components"]:
            k = c["uid"]
            prev = (old[k] or {}).get("lib_id")
            new = (parts[k] or {}).get("lib_id")
            rows_out.append(
                dict(
                    task=t,
                    arm=a,
                    uid=k,
                    query=c["search_query"],
                    old=prev,
                    new=new,
                    changed=prev != new,
                    passed=passed,
                )
            )
        if not passed:
            continue
        final = src / f"attempt_{len(history)}"
        text = read(final / "normalization.json")["normalized"]
        before = metrics(final / "evaluation")
        after = []
        reason = ""
        try:
            after = deliver(text, parts, bindings, CASES[t], dst, cat)
        except ValueError as exc:
            reason = str(exc)
        if after:
            assert len(after) == len(before) and max(abs(x - y) for x, y in zip(after, before)) < 1e-6
        xml.append(
            dict(
                task=t,
                arm=a,
                core_xml=bool(after),
                reason=reason,
                before=before,
                after=after,
                changed_bindings=bindings != read(src / "bindings.json"),
            )
        )
    table(OUT / "lookup.csv", rows_out)
    table(OUT / "cores.csv", xml)


if __name__ == "__main__":
    import sys

    catalog = SignedCatalog()
    if sys.argv[1:] == ["--history"]:
        OUT.mkdir()
        for q, uid, n, want in [
            ("power:+VCC", "VCC", "+VCC", "VCC"),
            ("power:-VEE", "VEE", "-VEE", "VEE"),
            ("power:-VCC", "VCC", "VCC", None),
            ("Power Supply", "P1", "", None),
            ("VEE", "VEE", "VCC", None),
            ("VEE", "VEE", "AVEE", None),
        ]:
            hit = catalog.lookup(dict(uid=uid, search_query=q, parameters=dict(net_name=n)))
            assert (hit or {}).get("lib_id") == want
        check_history(catalog)
    elif sys.argv[1:] == ["--paired"]:
        check_current(catalog)
