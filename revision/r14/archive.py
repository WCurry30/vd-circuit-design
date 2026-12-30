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


def trials():
    with (FINAL/'trial_index.csv').open() as stream:
        for row in csv.DictReader(stream):
            f = FINAL / row['record']
            data = read(f)
            attempts = data['attempts']
            n = data['selected_attempt']
            assert (row['passed']=='True') == bool(n) == data['passed']
            yield (row['model'], row['task'], int(row['repeat']), row['arm']), f.parent, data, (attempts[(n or len(attempts))-1] if attempts else {})


def deck(folder, attempt):
    return (folder / attempt['deck']).read_text() if attempt.get('deck') else None


def write(name, rows):
    with (OUT/name).open('w', newline='', encoding='utf-8-sig') as stream:
        w = csv.DictWriter(stream, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
