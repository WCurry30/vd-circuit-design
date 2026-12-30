"""Read frozen revised21 only. Print aggregate results, no requests or response IDs."""

import csv
import json
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import gzip
root = Path(__file__).resolve().parents[2] / 'experiment_results/final'


def traces():
    # Only requests are needed. Join the public call keys in memory.
    db = sqlite3.connect(':memory:')
    db.execute('create table prompts (reply text primary key, request text)')
    db.execute('create table slots (trial_id text, slot text, arm text, reply text)')
    with gzip.open(root / 'combined/records.jsonl.gz', 'rt', encoding='utf8') as stream:
        for line in stream:
            x = json.loads(line)
            db.execute('insert into prompts values(?,?)', (x['reply'], json.dumps(x['request'])))
    db.executemany('insert into slots values(?,?,?,?)', ((x['trial_id'],x['slot'],ids[x['trial_id']]['arm'],x['response_id']) for x in rows('calls')))
    db.execute('create view trace as select * from slots join prompts using(reply)')
    return db


def rows(name, folder="combined"):
    with (root / folder / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key(x):
    return (x["model"], x["k"], x["t"])


def count(g, c="effective"):
    return sum(int(x[c]) for x in g)


def table(g, columns=("effective", "core", "strict", "all_strict")):
    return [count(g, c) for c in columns]


trials = rows("trials")
ids = {x["trial_id"]: x for x in trials}
a = {(key(x), x["arm"]): x for x in trials}
assert len(a) == len(trials) == len(ids)
keys = sorted(k for k, arm in a if arm == "full")
assert len(keys) == 360
models = sorted({k[0] for k in keys})
tasks = sorted({k[2] for k in keys})
d = {(key(x), x["arm"]): x for x in rows("declaration_trials")}
assert len(d) == 720 and all(x["effective"] == a[k]["effective"] for k, x in d.items())


def yes(k, arm="full", col="effective"):
    return int(a[k, arm][col])


def pairs(group, other="pure", left="full"):
    outcomes = [(yes(k, left), yes(k, other)) for k in group]
    w, l = outcomes.count((1, 0)), outcomes.count((0, 1))
    return [
        len(group),
        sum(i for i, j in outcomes),
        sum(j for i, j in outcomes),
        w,
        l,
        w - l,
    ]


def stats(group, other):
    delta = Counter()
    for k in group:
        delta[k[-1]] += yes(k) - yes(k, other)
    v = [delta[t] for t in sorted(delta)]
    scale = 100 / len(group)
    assert len(group) % len(v) == 0
    ways = Counter({0: 1})
    for x in v:
        step = Counter()
        for m, n in ways.items():
            step[m + x] += n
            step[m - x] += n
        ways = step
    rng = random.Random(24031)
    sim = sorted(scale * sum(rng.choices(v, k=len(v))) for i in range(10000))
    return [round(x, 3) for x in (sum(v) * scale, sim[249], sim[9749])] + [
        sum(n for m, n in ways.items() if abs(m) >= abs(sum(v))) / 2 ** len(v)
    ]


print(
    "N, Full, Pure, Full only, Pure only, net. Last columns: pp, bootstrap CI and exact p"
)
for m in ["all"] + models:
    g = [k for k in keys if m in ("all", k[0])]
    assert all(yes(k, "full", "generation") for k in g)
    print(
        m,
        pairs(g),
        "Pure stop",
        pairs([k for k in g if not yes(k, "pure", "generation")]),
        "both started",
        pairs([k for k in g if yes(k, "pure", "generation")]),
        stats(g, "pure") if m == "all" else "",
    )
print("V3.2 feedback vs reuse")
for h in [False, True]:
    g = [k for k in keys if k[0] == "v32" and bool(yes(k, "reuse", "generation")) == h]
    print(
        h,
        pairs(g, "reuse", "feedback"),
        count([a[k, "reuse"] for k in g], "generation"),
    )
print(
    Counter(
        (x["model"], x["reason"]) for x in rows("no_generation") if x["arm"] == "reuse"
    )
)
print("Table 7, Full and Pure, accepted/core/strict/all_strict")
for t in ["all", "common"] + tasks:
    group = [
        k
        for k in keys
        if t == "all" or (t == "common" and yes(k) and yes(k, "pure")) or k[-1] == t
    ]
    print(t, *(table([d[k, b] for k in group]) for b in ("full", "pure")))
for b in ("full", "pure"):
    g = [x for (k, arm), x in d.items() if arm == b]
    core_miss = [x for x in g if x["effective"] == "1" and x["core"] == "0"]
    print(
        b,
        "exclusions",
        Counter(
            tuple(sorted({r.split(":")[1] for r in x["issues"].split(" | ")}))
            for x in core_miss
        ),
    )
    strict = [x for x in g if x["strict"] == "1"]
    print(
        "strict gaps",
        Counter(x["gap"] for x in strict),
        "mean declarations",
        mean(int(x["declared"]) for x in strict),
    )
    print(
        "drops by model", Counter(x["model"] for x in strict if x["all_strict"] == "0")
    )
    both = [
        d[k, b] for k in keys if all(d[k, r]["strict"] == "1" for r in ("full", "pure"))
    ]
    print("both strict", len(both), table(both), "items", count(both, "declared"))
miss = {
    x["trial_id"] for x in d.values() if x["strict"] == "1" and x["all_strict"] == "0"
}
gaps = [x for x in rows("declaration_gaps") if x["trial_id"] in miss]
print(
    "unresolved entries",
    len(gaps),
    Counter(x["kind"] for x in gaps),
    sum(bool(x["spice_ref"]) for x in gaps),
)
print("V4 paired vs independent")
v4 = [k for k in keys if k[0] == "v4"]
for drop in [
    [],
    ["007", "203"],
    ["007", "203", "204"],
    ["007", "203", "204", "208", "210"],
]:
    g = [k for k in v4 if k[2][-3:] not in drop]
    print(drop, pairs(g, "equal_call"), stats(g, "equal_call"))
for t in tasks:
    print(t, pairs([k for k in v4 if k[2] == t], "equal_call"))
print("held sets: effective/generation/tokens, core/strict/complete if present")
for p in ("same_first", "transfer_first"):
    for b in ("full", "feedback", "equal_call", "pure", "reuse"):
        g = [
            x
            for x in rows("held_trials", "paper_data")
            if x["pop"] == p and x["arm"] == b
        ]
        export = [
            x
            for x in rows("held_delivery", "paper_data")
            if x["pop"] == p and x["arm"] == b
        ]
        print(
            p,
            b,
            table(g, ["effective", "generation", "tokens"]),
            table(export, ["core", "strict", "all_strict"]) if export else "-",
            [x["t"] for x in g if x["effective"] == "0"],
        )
with traces() as db:
    hints = Counter(
        t
        for (t,) in db.execute(
            "select trial_id from trace where slot like 'generation_%' and request like '%Local CE%'"
        )
    )
    for b in ("full", "pure", "equal_call", "feedback"):
        g = [x for x in trials if x["arm"] == b and x["trial_id"] in hints]
        print(
            b,
            "CE requests/trials/recovered",
            sum(hints[x["trial_id"]] for x in g),
            len(g),
            count(g) - count(g, "first"),
            Counter(x["t"] for x in g),
        )
    bind = defaultdict(Counter)
    prompts = {}
    for tid, r in db.execute(
        "select trial_id, request from trace where slot='generation_1' and arm in ('full','pure','unbound','equal_call')"
    ):
        x = ids[tid]
        k = key(x)
        b = x["arm"]
        j = json.loads(r)
        prompts[k, b] = j
        s = j["messages"][-1]["content"]
        label = "Physical-to-SPICE bindings:"
        if label in s and b in ("full", "pure"):
            parts = json.JSONDecoder().raw_decode(s.split(label)[-1].strip())[0]
            bind[b].update(
                str(i["library_id"]) for i in parts if not i.get("spice_reference")
            )
    print("Non-SPICE bindings (prompt entries)", dict(bind))
    print(
        "Full vs independent initial messages identical",
        sum(
            prompts[k, "full"]["messages"] == prompts[k, "equal_call"]["messages"]
            for k in keys
        ),
    )
    for k in v4:
        if k[-1] in ("eda_209", "eda_210"):
            j, y = [prompts[k, b] for b in ("full", "unbound")]
            print(
                k,
                "same seed",
                j.get("seed") is not None and j.get("seed") == y.get("seed"),
                "same system",
                j["messages"][0] == y["messages"][0],
                [
                    (b, a[k, b]["measured"], a[k, b]["failure"])
                    for b in ("full", "unbound")
                ],
            )
att = defaultdict(list)
for x in rows("attempts"):
    att[x["trial_id"]].append(x)


def models_in(deck):
    return sorted(
        re.findall(
            r"\b(?:2N2222|LM2904|1N4733A|LED|EDA_NMOS)\b",
            "\n".join(
                l
                for l in deck.upper().splitlines()
                if l.startswith(("Q", "D", "X", "M"))
            ),
        )
    )


for cat in ("electrical_or_model", "wiring_or_mixed"):
    g = [
        x["trial_id"]
        for x in trials
        if x["arm"] == "full" and x["recovery"] == cat and x["effective"] == "1"
    ]
    diff = Counter()
    for tid in g:
        c = sorted(att[tid], key=lambda x: int(x["n"]))
        i, j = [models_in(z["deck"]) for z in (c[0], c[-1])]
        if i != j:
            diff[(tuple(i), tuple(j))] += 1
    print(
        cat,
        len(g),
        "CE exposed",
        sum(tid in hints for tid in g),
        "recognized model multiset changes",
        diff,
    )
print("Shared first failures and CE-excluded sensitivity, Full and Independent")
for m in ["all"] + models:
    group = [k for k in keys if m in ("all", k[0])]
    clean = [k for k in group if k[-1] not in ("eda_007", "eda_203")]
    joint = [
        k
        for k in group
        if not yes(k, "full", "first") and not yes(k, "equal_call", "first")
    ]
    shared = [k for k in clean if k in joint]
    print(
        m,
        "original",
        pairs(group, "equal_call"),
        "no CE",
        pairs(clean, "equal_call"),
        "both failed",
        pairs(joint, "equal_call"),
        "both failed no CE",
        pairs(shared, "equal_call"),
    )
    if m == "all":
        print(
            "no CE pooled, tokens and calls",
            [
                (
                    b,
                    sum(yes(k, b, "tokens") for k in clean),
                    sum(yes(k, b, "generation") for k in clean),
                )
                for b in ("full", "equal_call")
            ],
        )
print(
    "Full vs Pure excluding CE",
    pairs([k for k in keys if k[-1] not in ("eda_007", "eda_203")]),
)
print("remaining 13 tasks, total successes")
for b in ("full", "pure"):
    group = [
        x
        for (k, arm), x in d.items()
        if arm == b
        and k[2][-3:] not in ("007", "203", "204", "208", "210", "037", "209")
    ]
    print(b, len(group), table(group))
print(
    "Declared symbol resolution for each protocol across all positions",
    [
        (
            b,
            Counter(
                (
                    x["gap"] == "none",
                    x["gap"] == "no inventory",
                    bool(yes(k, b, "generation")),
                )
                for (k, arm), x in d.items()
                if arm == b
            ),
        )
        for b in ("full", "pure")
    ],
)
print("V4 Full vs Pure CE tasks:")
for m in ["all", "v4"]:
    for filt in [("007", "203"), ("007", "203", "204")]:
        print(
            m,
            filt,
            pairs([k for k in keys if m in ("all", k[0]) and k[2][-3:] in filt]),
        )
print(
    "Exact lookup at fixed candidate plan, pairs: wins/ties/losses, total reference items recovered (pooled occurrences)"
)
pl = {(x["model"], x["task"], x["mode"]): x for x in rows("planning")}
for layer in ("board", "electrical"):
    f = [x for (m, t, b), x in pl.items() if x["layer"] == layer and b == "full"]
    n = [pl[x["model"], x["task"], "no_exact"] for x in f]
    assert all(x["selected"] == y["selected"] for x, y in zip(f, n))
    print(
        layer,
        len(f),
        Counter(
            (float(x["recall"]) > float(y["recall"]))
            - (float(x["recall"]) < float(y["recall"]))
            for x, y in zip(f, n)
        ),
        [sum(sum(json.loads(x["covered"])) for x in g) for g in (f, n)],
        "reference occurrences",
        sum(len(json.loads(x["covered"])) for x in f),
    )
    print(
        "complete reference coverage",
        [sum(float(x["recall"]) == 1 for x in g) for g in (f, n)],
    )
print("EDA 205 example, V4 repeat 1")
tid = a[("v4", "1", "eda_205"), "full"]["trial_id"]
examples = sorted(att[tid], key=lambda x: int(x["n"]))
print(table([d[("v4", "1", "eda_205"), "full"]]))
for x in examples:
    print(
        x["n"],
        x["passed"],
        x["measured"],
        [
            l
            for l in x["deck"].splitlines()
            if l.startswith(("C1 ", "C2 ", "R1 ", "R2 "))
        ],
    )
with traces() as db:
    s = db.execute(
        "select request from trace where trial_id=? and slot='generation_2'", (tid,)
    ).fetchone()[0]
    print(
        "equal poles formula in retry request",
        "Equal isolated poles" in s,
        "62.08 in request",
        "62.08" in s,
    )
    print(
        "Generation settings",
        Counter(
            (j.get("temperature"), j.get("max_tokens"))
            for j in (
                json.loads(r)
                for (r,) in db.execute(
                    "select request from trace where slot like 'generation_%'"
                )
            )
        ),
    )
    print("Positions with auxiliary parts by protocol")
    for b in ("full", "pure"):
        g = [k for k in keys if (k, b) in prompts]
        parts = [
            json.JSONDecoder().raw_decode(
                prompts[k, b]["messages"][-1]["content"]
                .split("Physical-to-SPICE bindings:")[-1]
                .strip()
            )[0]
            for k in g
        ]
        print(
            b,
            len(g),
            sum(
                any(str(i["library_id"]).startswith("Conn_") for i in items)
                for items in parts
            ),
            sum(any(i["library_id"] == "GND" for i in items) for items in parts),
        )
print(
    "Full vs independent: paired task-level net by backbone, each total over 18 trials/task across 6 backbones"
)
print({t: pairs([k for k in keys if k[-1] == t], "equal_call")[-1] for t in tasks})
print("Full recoveries through delivery, effective/core/strict/all_declarations")
for label in (
    "initial",
    "recovered",
    "substantive",
    "wiring_or_mixed",
    "electrical_or_model",
    "no_CE_hint",
    "CE_hint",
):
    group = []
    for k in keys:
        x = a[k, "full"]
        if x["effective"] != "1":
            continue
        if x["first"] == "1":
            include = label == "initial"
        else:
            include = label in (
                "recovered",
                x["recovery"],
                "CE_hint" if x["trial_id"] in hints else "no_CE_hint",
            ) or (
                label == "substantive"
                and x["recovery"] in ("wiring_or_mixed", "electrical_or_model")
            )
        if include:
            group.append(d[k, "full"])
    print(label, table(group))
print("V4 paired full vs unbound", pairs(v4, "unbound"), stats(v4, "unbound"))
print("Pinned simultaneous first wins / failures for Full vs independent")
for g in (keys, v4):
    for state in ((1, 1), (1, 0), (0, 1), (0, 0)):
        print(
            len(g),
            state,
            pairs(
                [
                    k
                    for k in g
                    if (yes(k, "full", "first"), yes(k, "equal_call", "first")) == state
                ],
                "equal_call",
            ),
        )
print("Screened 6 baselines")
base = {"pure", "direct", "spicepilot", "feedback", "reuse", "equal_call"}
screened = [
    x for x in rows("terminal_audit") if x["arm"] in base and int(x["screenable"])
]
print(
    len(screened),
    sum(x["symbol_as_model"] == "1" or x["short_model_call"] == "1" for x in screened),
)
for k in keys:
    for b in ("full", "pure"):
        r = d[k, b]
        assert (
            0 <= int(r["all_strict"]) <= int(r["strict"]) <= int(r["core"]) <= yes(k, b)
        )
        assert int(r["all_strict"]) == int(r["strict"]) * int(r["gap"] == "none")
assert pairs(keys) == [360, 235, 211, 58, 34, 24]
assert pairs(v4, "equal_call") == [60, 46, 25, 23, 2, 21]
assert len(miss) == 62 and len(gaps) == 125 and all(not x["spice_ref"] for x in gaps)
print("Verified nesting and full-declaration gate across all 720 records.")
