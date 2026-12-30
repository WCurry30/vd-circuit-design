"""Separate original terminal decisions from a post-hoc numeric rail-name check."""
import csv
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from analyze_replication import ROOT, RESULTS, read

sys.path.insert(0, str(RESULTS.parent / "revision/development"))
from unified_benchmark import evaluate_candidate
from revision_spec import statements

WIDTH = dict(V=2, I=2, R=2, C=2, L=2, D=2, Q=3, X=5, M=4)


def canonical(deck):
    """Only rename distinct, grounded supply-source terminals to unused rail names."""
    devices = statements(deck)
    if any(d[0][0] not in WIDTH for d in devices):
        return None
    nodes = {node for d in devices for node in d[1:1+WIDTH[d[0][0]]]}
    pairs = [(d[1],d[0]) for d in devices if d[0] in ("VCC","VEE") and d[2]=="0"
             and re.fullmatch("[1-9][0-9]*",d[1]) and d[0] not in nodes]
    if not pairs or len(set(dict(pairs))) != len(pairs) or len(set(dict(pairs).values())) != len(pairs):
        return None
    rename = dict(pairs)
    lines = []
    for line in deck.splitlines():
        items = line.split()
        if items and items[0][0].upper() in WIDTH:
            n = WIDTH[items[0][0].upper()]
            items[1:n+1] = [rename.get(x,x) for x in items[1:n+1]]
            line = " ".join(items)
        lines.append(line)
    result = "\n".join(lines)
    assert statements(result) == [[d[0],*[rename.get(x,x) for x in d[1:1+WIDTH[d[0][0]]]],
                                    *d[1+WIDTH[d[0][0]]:]] for d in devices]
    return result


def diagnose(x, cases):
    result = x["result"]
    h = x["history"]
    last = h[-1] if h else {}
    joint = last.get("joint")
    row = dict(repeat=x["repeat"],task=result["task"],arm=result["arm"],effective=int(result["effective"]),
               category="no_joint_record" if h else "preparation",failures="",measurements="",numeric_rail_pass="")
    if joint:
        failures = [k for k,v in joint["structure"].items() if not v]
        electrical = joint["numerical"] and all(joint["bias"])
        assert last["passed"] == (electrical and not failures)
        row.update(failures=" ".join(failures),measurements=json.dumps(joint["measurements"]))
        if result["effective"]:
            row["category"] = "accepted"
        elif result["passed"]:
            row["category"] = "reference_only"
        elif not electrical:
            row["category"] = "both" if failures else "electrical"
        else:
            row["category"] = "structure_only"
            deck = last["evaluated_input"]
            renamed = canonical(deck)
            if renamed:
                with TemporaryDirectory() as tmp:
                    path = Path(tmp) / "input.cir"
                    for name, text in (("original",deck),("renamed",renamed)):
                        path.write_text(text)
                        check = evaluate_candidate(path, cases[row["task"]], Path(tmp)/name)
                        if name=="original":
                            assert not check.passed
                        else:
                            row["numeric_rail_pass"] = int(check.passed)
    return row


if __name__ == "__main__":
    cases = read(ROOT.parent / "qualify/requirements.json")
    with gzip.open(ROOT/"records.jsonl.gz","rt",encoding="utf8") as stream:
        rows = [diagnose(json.loads(line),cases) for line in stream]
    with (ROOT/"terminal_diagnostics.csv").open("w",newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for arm in sorted({x["arm"] for x in rows}):
        print(arm,Counter(x["category"] for x in rows if x["arm"]==arm))
    print("Post-hoc rename-only passes", [(x["repeat"],x["task"],x["arm"]) for x in rows if x["numeric_rail_pass"]==1])
