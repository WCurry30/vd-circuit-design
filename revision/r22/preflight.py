"""Evidence for the main comparison, independent of live V4 inference."""

from collections import Counter, defaultdict
from pathlib import Path
import csv, json, re, sqlite3, sys

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
out.mkdir(exist_ok=True, parents=True)


def rows(f):
    with (root / f).open(encoding="utf-8-sig", newline="") as fp:
        return list(csv.DictReader(fp))


def write(f, g):
    with (out / f).open("x", encoding="utf-8-sig", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=list(g[0]))
        w.writeheader()
        w.writerows(g)


up = rows("analog/upstream_scope.csv")
assert len(set((x["task"], x["file"]) for x in up)) == len(up) == 300
cells = {x["file"]: x for x in up}
assert len(cells) == 15
labels = [
    "gain stage",
    "multistage amplifier",
    "common-drain buffer",
    "common-gate amplifier",
    "cascode amplifier",
    "NMOS inverter",
    "logic inverter",
    "current source",
    "compensated op-amp",
    "diode-loaded amplifier",
    "op-amp",
    "current mirror",
    "differential op-amp",
    "resistively loaded op-amp",
    "differential op-amp",
]
info = []
for i, role in enumerate(labels, 1):
    f = f"subcircuit_lib/p{i}_lib.py"
    g = [x for x in up if x["file"] == f]
    assert len(g) == 20 and all(
        x["unmodified_allowed"] == "0"
        and all(int(x[v]) > 0 for v in ["models", "voltage_sources", "mos_devices"])
        for x in g
    )
    info.append(
        dict(
            role=role,
            **{
                k: v
                for k, v in cells[f].items()
                if k not in ["task", "topology", "unmodified_allowed"]
            },
            allowed=0,
            checked=len(g),
        )
    )
write("upstream.csv", info)
tr = {x["trial_id"]: x for x in rows("combined/trials.csv")}
ver = rows("paper_data/circuit_versions.csv")
assert len(ver) == len(tr) == 2880
changed = {x["trial_id"] for x in ver if x["reprocessed"] == "1"}
assert len(changed) == 169 and changed == {
    x["trial_id"] for x in rows("combined/delta.csv")
}
kk = lambda x: (x["model"], x["k"], x["t"])
paired = {
    b: {kk(tr[t]) for t in changed if tr[t]["arm"] == b} for b in ["full", "equal_call"]
}
assert (
    paired["full"]
    == paired["equal_call"]
    == {
        kk(tr[x["trial_id"]])
        for x in rows("../revised20/check/fixed/pairs.csv")
        if x["fallback"] == "1"
    }
)
summary = []
for m in sorted({x["model"] for x in tr.values()}):
    for a in (
        "full",
        "equal_call",
        "pure",
        "reuse",
        "feedback",
        "direct",
        "spicepilot",
    ):
        g = [
            x
            for x in ver
            if tr[x["trial_id"]]["model"] == m and tr[x["trial_id"]]["arm"] == a
        ]
        assert len(g) == 60
        assert all(
            tr[x["trial_id"]]["effective"] == x["r21_effective"]
            and (x["trial_id"] in changed or x["r19_effective"] == x["r21_effective"])
            for x in g
        )
        summary.append(
            dict(
                model=m,
                arm=a,
                reviewed=sum(x["trial_id"] in changed for x in g),
                before=sum(int(x["r19_effective"]) for x in g),
                after=sum(int(x["r21_effective"]) for x in g),
                gain=sum(x["r19_effective"] < x["r21_effective"] for x in g),
                loss=sum(x["r19_effective"] > x["r21_effective"] for x in g),
            )
        )
write("version_matrix.csv", summary)
db = sqlite3.connect(
    (root / "combined/replay.sqlite").as_uri() + "?mode=ro&immutable=1", uri=True
)
pure = defaultdict(Counter)
for tid, slot, response in db.execute(
    "select trial_id,slot,response from trace where arm='pure' and slot like 'planning_%' order by trial_id,slot"
):
    line = json.loads(response)["choices"][0]["message"]["content"]
    c = pure[tid]
    c["requests"] += 1
    blocks = re.findall(r"```json\s*(.*?)```", line, flags=re.I | re.S)
    try:
        obj = json.loads(blocks[0] if len(blocks) == 1 else line)
    except ValueError:
        c["unparsed"] += 1
        c["invalid_text_parameters"] += int(
            bool(re.search(r'"parameters"\s*:\s*"', line))
        )
        continue
    if not isinstance(obj, dict):
        continue
    for key in ["queries", "components"]:
        for p in obj.get(key, []) if isinstance(obj.get(key), list) else []:
            if not isinstance(p, dict):
                continue
            c[key] += 1
            c[key + "_string"] += int(isinstance(p.get("parameters"), str))
assert len(pure) == 360
pg = []
for generated in [True, False]:
    g = [c for t, c in pure.items() if bool(int(tr[t]["generation"])) == generated]
    totals = Counter()
    for c in g:
        totals.update(c)
    pg.append(
        dict(
            started=generated,
            n=len(g),
            **{
                v: totals[v]
                for v in [
                    "requests",
                    "queries",
                    "queries_string",
                    "components",
                    "components_string",
                    "unparsed",
                    "invalid_text_parameters",
                ]
            },
        )
    )
write("pure_parameters.csv", pg)
print("Pure", pg)
agg = []
for b in ("feedback", "reuse"):
    group = [x for x in rows("analog/analog_trials.csv") if x["arm"] == b]
    assert len(group) == 360
    agg.append(
        dict(
            arm=b,
            **{
                v: sum(int(x[v]) for x in group)
                for v in (
                    "generated",
                    "execution_feedback",
                    "circuit_feedback",
                    "selected",
                    "selector_failed",
                    "expanded_trials",
                    "expanded_instances",
                    "accepted_with_cell",
                    "effective",
                )
            },
        )
    )
write("protocol_evidence.csv", agg)
print(agg)
print([r for r in summary if r["reviewed"]])
print("complete")
