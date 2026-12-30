"""Materialize the shared twenty-task protocol from qualified specifications."""

import hashlib
import json
from pathlib import Path

from qualify_reference_tasks import proposed_checks, TOPOLOGIES
from unified_benchmark import MODEL_CONTRACT


ROOT = Path(__file__).resolve().parents[1] / 'benchmark'
ADDITIONS = {
    'eda_201': 'Design a loaded inverting op-amp amplifier with a gain of -5 at 1 kHz, dual 5 V supplies and a 2 kohm output load.',
    'eda_202': 'Design a four-resistor op-amp difference amplifier with a differential gain of 5 at 1 kHz and dual 12 V supplies. With both inputs driven by the same 1 V AC signal, the output AC magnitude must not exceed 0.01 V.',
    'eda_203': 'Design a common-emitter NPN amplifier with a gain of -5 at 1 kHz, an unbypassed emitter-degeneration resistor, input and output coupling capacitors, a bias divider, a 12 V supply and a 4.7 kohm output load.',
    'eda_204': 'Design a two-stage common-emitter NPN amplifier with a total gain of +25 at 1 kHz. Use two capacitively coupled transistor stages, independent bias dividers and emitter resistors, a 12 V supply and a 10 kohm output load.',
    'eda_205': 'Design a low-pass filter comprising two sequential RC sections, each followed by an op-amp buffer, with an overall cutoff of 500 Hz and unity passband gain. Use dual 12 V supplies.',
    'eda_206': 'Design a unity-gain Sallen-Key low-pass filter with a Butterworth response and a cutoff of 2000 Hz using dual 12 V supplies. Use one op-amp buffer and the two-resistor, two-capacitor Sallen-Key feedback network.',
    'eda_207': 'Design a loaded 5.1 V Zener reference with a series feed resistor and a 1 kohm output load. The output must meet the voltage target at both 9 V and 12 V input supplies.',
    'eda_208': 'Design a 4.4 V regulated output using a 5.1 V Zener reference and an NPN emitter-follower buffer from a 12 V supply. Meet the output target with both 470 ohm and 1 kohm loads.',
    'eda_209': 'Design a constant-current LED driver delivering 10 mA from a 5 V supply using an op-amp current-sense loop, an N-channel MOSFET, a sense resistor, a resistor-divider reference and supply decoupling.',
    'eda_210': 'Design a constant-current LED sink delivering 6 mA at both 9 V and 12 V supplies. Use two NPN transistors: a pass transistor in the LED branch and a feedback transistor sensing its emitter-resistor voltage and controlling its base.',
}


def main():
    parent_path = ROOT / 'parent_synthesis_10.json'
    parent = {case['id']: case for case in json.loads(parent_path.read_text())}
    cases = []
    for task_id, checks in proposed_checks().items():
        requirement = parent[task_id]['user_requirement'] if task_id in parent else ADDITIONS[task_id]
        nodes = checks[0]['nodes']
        if checks[0]['target']['metric'] in {'dc_voltage_v', 'load_current_a'}:
            interface = ('This is a DC power circuit. Its input connector is the positive supply node VCC; '
                         'OUT is the regulated output or pass-device drain/collector, and 0 is ground. '
                         'Do not insert a zero-volt signal source at the power input. '
                         'Connect the power-input feed to a nonzero DC supply at VCC. ')
        elif nodes.get('input_negative', '0') != '0':
            interface = ('Use INP and INN as the differential input nodes, OUT for output and 0 for ground. '
                         'Use VIP from INP to 0 and VIN from INN to 0 as the input sources. ')
        else:
            interface = ('Use IN for a signal input, OUT for output and 0 for ground. '
                         'For AC analysis, use VIN from IN to 0 with DC 0 and AC 1. ')
        interface += ('Use VCC as the positive supply node. When an output load is specified, '
                      'use RLOAD from OUT to 0. For LED tasks use a zero-volt source VLOAD '
                      'between the LED cathode and the pass-device drain/collector at OUT. '
                      'Use the explicitly named supply and load elements in the tests below. '
                      'Analysis is small-signal AC or DC operating point at nominal 27 C.\n'
                      + MODEL_CONTRACT + '\nAcceptance tests:\n' + json.dumps(checks, indent=2))
        cases.append({'id': task_id, 'user_requirement': requirement,
                      'interface': interface, 'checks': checks, 'topology': TOPOLOGIES[task_id],
                      'targets': checks[0]['target'],
                      'exposure': 'development' if task_id in parent else 'new_task',
                      'parent_benchmark_id': task_id if task_id in parent else None,
                      'reference_sha256': hashlib.sha256((ROOT / 'references' / (task_id + '.cir')).read_bytes()).hexdigest()})
        if TOPOLOGIES[task_id] in {'ce', 'degenerated_ce', 'two_ce'}:
            cases[-1]['operating_point_requirement'] = 'npn_forward_active_v1'
            cases[-1]['interface'] += ('\nOperating-point acceptance: every top-level NPN transistor must have '
                                      'Vc > Vb > Ve under each declared condition, with a reliably converged '
                                      'DC operating point. Numerical gain alone is insufficient.')
        if task_id == 'eda_209':
            cases[-1]['reference_divider_required'] = True
            cases[-1]['interface'] += ('\nThe requested resistor-divider reference must have resistive arms '
                                      'to VCC and ground and a DC resistive connection to the positive '
                                      'input of the op-amp controlling the current-sense loop.')
    artifact = {'version': 'unified20-development-v5', 'status': 'qualified references; pending pilot and formal freeze',
                'parent_sha256': hashlib.sha256(parent_path.read_bytes()).hexdigest(),
                'model_hashes': {name: hashlib.sha256((ROOT / 'models' / name).read_bytes()).hexdigest()
                                 for name in ('LM2904.lib', 'discrete.lib')},
                'selection': 'first joint numerical and topology acceptance', 'cases': cases}
    destination = ROOT / 'synthesis_20.json'
    destination.write_text(json.dumps(artifact, indent=2) + '\n')
    print(json.dumps({'tasks': len(cases), 'destination': str(destination)}))


if __name__ == '__main__':
    main()
