"""Compare archived planning replies through the old and corrected JSON cleaner."""

import argparse
import hashlib
import json
from pathlib import Path

from test_planner_json import load_cleaner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-source', type=Path, required=True)
    parser.add_argument('--responses', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    current = Path(__file__).with_name('circuit_planner_v.py')
    old, new = load_cleaner(args.old_source), load_cleaner(current)
    rows = []
    for path in sorted(args.responses.glob('call_*/response.json')):
        text = json.loads(path.read_text())['choices'][0]['message']['content']
        try:
            original = json.loads(text)
        except json.JSONDecodeError:
            continue
        if not isinstance(original, dict) or 'components' not in original:
            continue
        row = {'call': path.parent.name, 'response_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        for label, cleaner in [('old', old), ('corrected', new)]:
            try:
                row[label + '_preserves_json'] = json.loads(cleaner(text)) == original
            except (ValueError, TypeError):
                row[label + '_preserves_json'] = False
        rows.append(row)
    report = {'scope': 'offline parser replay; no model calls or outcome selection',
              'old_source_sha256': hashlib.sha256(args.old_source.read_bytes()).hexdigest(),
              'corrected_source_sha256': hashlib.sha256(current.read_bytes()).hexdigest(), 'responses': rows}
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
