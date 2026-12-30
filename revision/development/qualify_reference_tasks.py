"""Numerical qualification of proposed references, before any method generation."""

import argparse
import hashlib
import json
from pathlib import Path

from shared_spice_evaluator import evaluate_conditions, _sanitize_deck
from benchmark_structure import topology_checks


ROOT = Path(__file__).resolve().parents[1]

TOPOLOGIES = dict(zip(
    [f"eda_{index}" for index in range(201, 211)],
    ['loaded_inverter', 'difference_amplifier', 'degenerated_ce', 'two_ce',
     'two_buffered_rc', 'sallen_key', 'loaded_zener', 'buffered_zener',
     'opamp_nmos_led', 'two_bjt_led']))
TOPOLOGIES.update(dict(zip(
    ['eda_005', 'eda_006', 'eda_007', 'eda_008', 'eda_009', 'eda_010', 'eda_016', 'eda_024', 'eda_027', 'eda_037'],
    ['inverter', 'noninverting_ac', 'ce', 'mic_preamp', 'passive_rc',
     'buffered_rc', 'zener', 'single_supply_audio', 'active_rc', 'opamp_nmos_led'])))

NEGATIVES = {
    'eda_005': [('XU1 0 NM', 'XU1 IN NM'), ('RIN IN NM 10k', 'RIN NM 0 10k'), ('RF OUT NM 100k', 'RF OUT NM 90k')],
    'eda_006': [('CIN IN NP 10u', 'RBYPASS IN NP 1m')],
    'eda_007': [('COUT C OUT 10u', 'RBYPASS C OUT 1m')],
    'eda_008': [('RMIC VCC IN 2.2k', '* missing microphone bias')],
    'eda_009': [('R1 IN OUT 15.915k', 'R1 IN OUT 159.15k')],
    'eda_010': [('XU1 NP OUT VCC VEE OUT LM2904', 'EBUF OUT 0 NP 0 1')],
    'eda_016': [('DZ 0 OUT 1N4733A', 'DZ OUT 0 1N4733A')],
    'eda_024': [('COUT AOUT OUT 10u', 'RBYPASS AOUT OUT 1m')],
    'eda_027': [('CF OUT NM 10n', 'CF OUT 0 10n')],
    'eda_037': [('M1 OUT GATE SENSE SENSE EDA_NMOS W=10u L=1u', 'Q1 OUT GATE SENSE 2N2222')],
    'eda_201': [('XU1 0 NM', 'XU1 IN NM'), ('RIN IN NM 10k', 'RIN NM 0 10k'), ('RF OUT NM 50k', 'RF OUT NM 40k')],
    'eda_202': [('R4 NP 0 50k', 'R4 NP 0 100k')],
    'eda_203': [('RE E 0 360', 'RE E 0 360\nCE E 0 100u')],
    'eda_204': [('Q1 C1 B1 E1 2N2222', '* missing first transistor')],
    'eda_205': [('XU1 N1 BUF VCC VEE BUF LM2904', 'EBUF BUF 0 N1 0 1')],
    'eda_206': [('C1 N1 OUT 20n', 'C1 N1 0 20n')],
    'eda_207': [('RLOAD OUT 0 1k', '* missing load')],
    'eda_208': [('Q1 VCC B OUT 2N2222', 'Q1 VCC OUT B 2N2222')],
    'eda_209': [('M1 OUT GATE SENSE SENSE EDA_NMOS W=10u L=1u', 'Q1 OUT GATE SENSE 2N2222')],
    'eda_210': [('Q2 B SENSE 0 2N2222', '* missing feedback transistor')],
}


