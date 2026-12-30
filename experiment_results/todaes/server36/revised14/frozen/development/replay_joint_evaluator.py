"""Reevaluate every archived attempt without rewriting original trial records."""

import argparse
import hashlib
import json
from pathlib import Path

from unified_benchmark import ROOT, evaluate_candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dataset', type=Path, default=ROOT / 'synthesis_20.json')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    cases = {c['id']: c for c in json.loads(args.dataset.read_text())['cases']}
    rows = []
    skipped = []
    records = sorted(args.archive.glob('units/*/*/*/*/record.json'))
    for record_path in records:
        record = json.loads(record_path.read_text())
        for attempt in record['attempts']:
            if not attempt.get('deck'):
                skipped.append({'record': str(record_path.relative_to(args.archive)),
                                'attempt': attempt['attempt'], 'reason': 'no generated deck'})
                continue
            source = record_path.parent / attempt['deck']
            relative = source.relative_to(args.archive)
            result = evaluate_candidate(source, cases[record['task_id']], args.output / relative.parent)
            rows.append({'source': str(relative), 'original': attempt['evaluation'],
                         'reevaluated': result.as_dict()})
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
              for p in Path(__file__).parent.glob('*.py')}
    report = {'archive': str(args.archive.resolve()), 'source_hashes': hashes,
              'dataset_sha256': hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
              'records': len(records), 'skipped': skipped,
              'note': 'Offline diagnostic replay; not new trials or formal comparative results.',
              'attempts': rows}
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'attempts': len(rows), 'accepted': sum(r['reevaluated']['passed'] for r in rows),
                      'changed': [r['source'] for r in rows
                                  if r['original']['passed'] != r['reevaluated']['passed']]}))


if __name__ == '__main__':
    main()
