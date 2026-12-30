"""Offline real-sandbox baseline validation with a known valid PySpice reply."""

import argparse
import json
from pathlib import Path

from generation_adapters import DirectSpiceBaseline, AnalogCoderSharedAdapter, SpicePilotPromptAdapter
from unified_benchmark import ROOT, evaluate_candidate


class FixtureClient:
    def __init__(self, content):
        self.content = content

    def chat(self, messages, **kwargs):
        return {'choices': [{'message': {'content': self.content}}],
                'model': 'offline-fixture', 'usage': {}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--analogcoder', type=Path, required=True)
    parser.add_argument('--spicepilot', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    cases = json.loads((ROOT / 'synthesis_20.json').read_text())['cases']
    rows = []
    for case in [row for row in cases if row['id'] in {'eda_005', 'eda_202', 'eda_209'}]:
        deck = (ROOT / 'references' / (case['id'] + '.cir')).read_text()
        code = ('from PySpice.Spice.Netlist import Circuit\ncircuit = Circuit("offline fixture")\n'
                + 'circuit.raw_spice = ' + repr(deck) + '\n')
        kwargs = {'temperature': .3, 'max_calls': 1, 'ngspice': 'ngspice', 'timeout_seconds': 90,
                  'evaluator': lambda source, output, **options: evaluate_candidate(source, case, output, **options)}
        adapters = {
            'direct': DirectSpiceBaseline(FixtureClient('```spice\n' + deck + '\n```'), **kwargs),
            'analogcoder': AnalogCoderSharedAdapter(FixtureClient('```python\n' + code + '\n```'),
                                                    analogcoder_root=args.analogcoder, **kwargs),
            'spicepilot': SpicePilotPromptAdapter(FixtureClient('```python\n' + code + '\n```'),
                                                 spicepilot_root=args.spicepilot, **kwargs),
        }
        for name, adapter in adapters.items():
            result = adapter.run(case, args.output / case['id'] / name, seed=1)[0]
            rows.append({'task': case['id'], 'adapter': name, 'passed': bool(result.evaluation and result.evaluation.passed),
                         'error': result.error})
    report = {'scope': 'known valid responses; no model calls', 'checks': rows,
              'passed': all(row['passed'] for row in rows)}
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
