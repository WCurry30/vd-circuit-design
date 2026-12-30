"""Private R16 evidence pack. Exclude credentials, generated programs and sandbox internals."""

from pathlib import Path
import csv, tarfile, re

src = Path(__file__).resolve().parent
out = src.parents[1] / "experiment_results/todaes"
root = out / "revised16"
assert not (root / "STOP").exists()
items = {}


def add(f, path=None):
    key = path or str(f.relative_to(out))
    assert f.is_file() and not f.is_symlink() and key not in items
    items[key] = f


for key in ["protocol.json", "baseline_protocol.json", "README.txt"]:
    add(root / key, key)
add(out / "revised15/slice_protocol.json", "slice_protocol.json")
add(out / "revised14/patch12/qualify/requirements.json", "requirements.json")
for f in (root / "lookup").glob("*.csv"):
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
for f in (root / "qwen38").rglob("*.json"):
    if str(f.relative_to(out)) not in items and "sandbox" not in f.parts:
        add(f)
for path, f in items.items():
    assert not re.search(rb"\bsk-[A-Za-z0-9_-]{24,}|Bearer [A-Za-z0-9_-]{24,}", f.read_bytes()), path
with tarfile.open(root / "r16_archive.tar.gz", "x:gz", compresslevel=4) as arc:
    for path, f in sorted(items.items()):
        arc.add(f, arcname=path, recursive=False)
print(len(paths), len(items))
