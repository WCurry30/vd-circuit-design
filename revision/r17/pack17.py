"""Private R17 evidence pack. Exclude credentials, generated programs and sandbox internals."""

from pathlib import Path
import csv, tarfile, re

src = Path(__file__).resolve().parent
out = src.parents[1] / "experiment_results/todaes"
oldroot=out/"revised16"
root = out / "revised17"
assert not (root / "STOP").exists()
items = {}


def add(f, path=None):
    key = path or str(f.relative_to(out))
    assert f.is_file() and not f.is_symlink() and key not in items
    items[key] = f


for key in ["protocol.json", "README.txt", "transport_parity.json", "route_probe.json", "responses_probe.json", "responses_format_probe.json"]:
    add(root / key, key)
add(out / "revised15/slice_protocol.json", "slice_protocol.json")
add(out / "revised14/patch12/qualify/requirements.json", "requirements.json")
for f in (oldroot / "lookup").glob("*.csv"):
    add(f, "combined/" + f.name)
for name in ["archive_sources.json", "archive_pool.csv"]:
    add(out / "revised15/contrast" / name, "revised15/contrast/" + name)
for f in src.glob("*.py"):
    add(f, "scripts/" + f.name)
for f in (root / "combined").iterdir():
    add(f, "combined/" + f.name)
with (root / "combined/trials.csv").open(encoding="utf-8-sig") as s:
    paths = {out / r["evidence"] for r in csv.DictReader(s)}
for d in paths:
    for f in d.rglob("*"):
        if f.is_file() and f.suffix in [".json", ".kicad_sch", ".xml", ".cir"] and "sandbox" not in f.parts:
            add(f)
for old in ["interrupted", "interrupted2"]:
    for f in (out / "revised15" / old).rglob("transport.json"):
        add(f)
        add(f.parent / "request.json")
for f in (out / "revised15/qwen38/2/eda_027/feedback").glob("*.json"):
    if str(f.relative_to(out)) not in items:
        add(f)
for f in (oldroot / "qwen38").rglob("*.json"):
    if str(f.relative_to(out)) not in items and "sandbox" not in f.parts:
        add(f)
add(oldroot/'baseline_protocol.json','baseline_protocol.json')
add(oldroot/'combined/trials.csv','previous_trials.csv')
for name in ('revised13/results','revised14/combined'):
    for stem in ('trials','delivery'):add(out/name/(stem+'.csv'))
add(out/'revised14/diagnostics/human_cost.csv')
for f in (root/'aux').glob('*.csv'):add(f,'aux/'+f.name)
for folder in ('selection','board'):
    for f in (root/folder).rglob('*'):
        if f.is_file() and f.suffix in ('.json','.csv','.xml','.cir','.kicad_sch','.dat') and 'sandbox' not in f.parts:add(f)
for x in ('probe_1.json','probe_2.json','probe_fresh.json','stability.json'):add(root/x)
for f in root.glob('indexes/*/status.json'):add(f)
for d in ('stable1','stable2','pristine','parallelcheck'):add(root/d/'changes.json')
for f in (root/'stable1/selection/no_elaboration').glob('*/full/*.json'):
    if f.name in ('retrieved.json','decision.json','candidates.json'):add(f)
for f in (out/'revised2/board_bound/board_highpass_050/full/planning_1').glob('*.json'):
    if f.name in ('request.json','response.json','meter.json'):add(f)
if (root/'interrupted402').is_dir():
    for f in (root/'interrupted402').rglob('*.json'):
        if 'sandbox' not in f.parts:add(f)
    for f in (root/'billing_stop').iterdir():
        if f.suffix in ('.csv','.json'):add(f)
    add(root/'rewind/verified.json')
for folder in ('interrupted_timeout','interrupted_local','awaited'):
    for f in (root/folder).rglob('*.json'):
        if 'sandbox' not in f.parts:add(f)
add(root/'rewindtimeout/verified.json')
assert len(paths)==1260
for path, f in items.items():
    assert not re.search(rb"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", f.read_bytes()), path
with tarfile.open(root / "r17_archive.tar.gz", "x:gz", compresslevel=4) as arc:
    for path, f in sorted(items.items()):
        arc.add(f, arcname=path, recursive=False)
print(len(paths), len(items))
