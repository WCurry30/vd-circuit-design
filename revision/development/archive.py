"""Read immutable TODAES submission records. All derived data go to a sibling tree."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FINAL = ROOT / 'experiment_results/final'
OUT = FINAL.parent / 'todaes'
OUT.mkdir(exist_ok=True)
MODELS = ('v4','v32','gpt4o','gpt55','qwen36','qwen38')


def read(path):
    return json.loads(path.read_text())


CASES = {c['id']:c for c in read(ROOT/'revision/benchmark/synthesis_20.json')['cases']}


def write(name, rows):
    with (OUT/name).open('w', newline='', encoding='utf-8-sig') as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
