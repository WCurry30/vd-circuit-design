"""Isolate extraction changes using archived replies, without model calls."""

import argparse
import hashlib
import json
from pathlib import Path

from spice_contract import extract_spice_deck
from unified_benchmark import ROOT, evaluate_candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unit', type=Path, required=True)
    parser.add_argument('--task', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    dataset = ROOT / 'synthesis_20.json'
    case = next(c for c in json.loads(dataset.read_text())['cases'] if c['id'] == args.task)
    rows = []
    for source in sorted((args.unit / 'calls').glob('call_*/response.json')):
        row = {'source': str(source.resolve()),
               'response_sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
        output = args.output / source.parent.name
        output.mkdir()
        raw = json.loads(source.read_text())['choices'][0]['message']['content']
        try:
            deck = output / 'extracted.cir'
            deck.write_text(extract_spice_deck(raw))
            row['evaluation'] = evaluate_candidate(deck, case, output / 'evaluation').as_dict()
        except ValueError as error:
            row['extraction_error'] = str(error)
        rows.append(row)
    report = {'task': args.task, 'scope': 'Extraction-only offline diagnostic, no expert cleanup or new trial.',
              'dataset_sha256': hashlib.sha256(dataset.read_bytes()).hexdigest(),
              'source_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in Path(__file__).parent.glob('*.py')}, 'responses': rows}
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps([{'call': Path(r['source']).parent.name,
                       'extraction_error': r.get('extraction_error'),
                       'passed': r.get('evaluation', {}).get('passed'),
                       'detail': r.get('evaluation', {}).get('detail')} for r in rows]))


if __name__ == '__main__':
    main()
