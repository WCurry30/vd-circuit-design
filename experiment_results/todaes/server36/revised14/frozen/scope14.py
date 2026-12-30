"""Public-contract exposure, transfer constraints and first-pass provenance. Read-only."""

from check14 import ROOT, read, save, frozen
from pure_binding import FORMAL
from r9_summary import load, write

assert read(ROOT / "frozen/public_scopes.json") == FORMAL["public_topology_scope"]
from transfer14 import SCOPES

assets = frozen()
reports = []
gs = []
rows = []
cases = read(ROOT / "qualify/requirements.json")
contract = SCOPES
first = (ROOT / "freeze_time.txt").stat().st_mtime
assert max(f.stat().st_mtime for f in (ROOT / "qualify").glob("*") if f.is_file()) <= first
oldids = set(x["response_id"] for x in load(ROOT / "checks/r12/calls.csv"))
oldids.update(x["response_id"] for x in load(ROOT.parent / "revised13/unified/calls.csv"))
ids = set()
asked = []
received = []
for k, c in cases.items():
    for a in read(ROOT / "qualify/protocol.json")["blocks"]["1"]["orders"][k]:
        d = ROOT / "held/1" / k / a
        requests = sorted(d.glob("*/request.json"))
        turns = 0
        for path in requests:
            data = read(path)
            answer = path.parent / "response.json"
            rid = read(answer)["id"]
            assert rid not in oldids and rid not in ids
            ids.add(rid)
            asked.append(path.stat().st_mtime)
            received.append(answer.stat().st_mtime)
            if not path.parent.name.startswith("generation"):
                continue
            turns += 1
            s = "\n".join(x["content"] for x in data["messages"])
            reports.append(
                dict(
                    task=k,
                    arm=a,
                    turn=turns,
                    requirement=int(c["user_requirement"] in s),
                    interface=int(c["interface"] in s),
                    scope=int(contract[c["topology"]] in s),
                    slot=str(path.relative_to(ROOT)),
                )
            )
        rows.append(dict(task=k, arm=a, n=len(requests), turns=turns))
assert min(asked) > first and len(ids) == len(asked)
write(ROOT / "checks/exposure.csv", reports)
write(ROOT / "checks/slots.csv", rows)
info = dict(
    snapshot_comparisons=assets,
    public_scopes_equal=True,
    generations=len(reports),
    all_exact=sum(all(r[x] for x in ("requirement", "interface", "scope")) for r in reports),
    requests=len(ids),
    before_generation=True,
    wall_seconds=round(max(received) - min(asked), 2),
    timeouts=len(list((ROOT / "held").rglob("transport.json"))),
)
save(ROOT / "checks/run.json", info)
print(info)
