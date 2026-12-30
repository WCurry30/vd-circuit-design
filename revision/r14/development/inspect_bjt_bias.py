"""Measure archived BJT operating points with the shared fixed models."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from revision_spec import statements
from unified_benchmark import fixed_model_deck


def bias_summary(devices):
    summaries = []
    for device in devices:
        state = ('collector below base; check saturation and collector headroom'
                 if device['vc'] <= device['vb'] else
                 'collector above base; evaluate gain with the measured bias')
        summaries.append(f"{device['device']}: Vc={device['vc']:.6g} V, "
                         f"Vb={device['vb']:.6g} V, Ve={device['ve']:.6g} V, "
                         f"Vce={device['vce']:.6g} V; {state}.")
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deck', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--diagnostic-load', type=float)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    source = args.deck.read_text()
    if args.diagnostic_load is not None:
        if args.diagnostic_load <= 0:
            raise ValueError('diagnostic load must be positive')
        source += f'\nR_DIAGNOSTIC_LOAD OUT 0 {args.diagnostic_load}\n'
    bjts = [r for r in statements(source) if r[0].startswith('Q') and len(r) >= 5]
    nodes = sorted({node for q in bjts for node in q[1:4]})
    if not nodes or any(not re.fullmatch(r'[A-Za-z0-9_]+', node) for node in nodes):
        raise ValueError('no supported BJT terminal nodes')
    trace = (args.output / 'bias.txt').resolve()
    deck = args.output / 'bias.cir'
    text = fixed_model_deck(source)
    text = re.sub(r'(?im)^\.end\s*$', '', text)
    expressions = ' '.join(f'v({node})' for node in nodes)
    deck.write_text(text + f'\n.control\nop\nwrdata {trace} {expressions}\nquit\n.endc\n.end\n')
    process = subprocess.run(['ngspice', '-b', str(deck.resolve())],
                             capture_output=True, text=True, timeout=90)
    (args.output / 'ngspice.log').write_text(process.stdout + process.stderr)
    if process.returncode or not trace.exists():
        raise RuntimeError('operating point failed; inspect ngspice.log')
    values = [float(x) for x in trace.read_text().splitlines()[-1].split()]
    if len(values) != 2 * len(nodes):
        raise ValueError('unexpected operating point trace')
    voltages = dict(zip(nodes, values[1::2]))
    rows = [{'device': q[0], 'vc': voltages[q[1]], 'vb': voltages[q[2]],
             've': voltages[q[3]], 'vce': voltages[q[1]] - voltages[q[3]],
             'vbe': voltages[q[2]] - voltages[q[3]]} for q in bjts]
    report = {'source': str(args.deck.resolve()), 'devices': rows,
              'diagnostics': bias_summary(rows),
              'diagnostic_load_ohms': args.diagnostic_load,
              'scope': 'Diagnostic intervention only; not a generated trial outcome.'}
    (args.output / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
