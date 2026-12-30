"""Component study: paired planning candidates and deterministic retrieval ablations."""
import argparse
import ast
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def parse_plan(planner, raw):
    if not raw:
        return None
    cleaned = planner._clean_and_repair_json(raw)
    try:
        plan = json.loads(cleaned)
    except (ValueError, TypeError):
        try:
            plan = ast.literal_eval(cleaned)
        except (ValueError, SyntaxError):
            return None
    if not isinstance(plan, dict) or not isinstance(plan.get('components'), list):
        return None
    if not plan['components'] or any(not isinstance(c, dict) or not isinstance(c.get('search_query'), str)
                                     or not c['search_query'].strip() for c in plan['components']):
        return None
    return plan


def score_candidate(planner, summary, plan):
    # Same semantic and lexical score as CircuitPlannerFinal.generate_plan.
    semantic = planner.semantic_prm_score(summary, plan['cleaned'])
    text = str(plan['data']['components']).lower()
    bonus = .15 if 'lm2904' in text else .02 if 'amplifier' in text or 'opamp' in text else 0
    bonus += .02 if 'capacitor' in text or 'cap' in text else 0
    bonus += .02 if 'resistor' in text or 'res' in text else 0
    bonus += .03 if 'speaker' in text or 'mic' in text else 0
    return semantic + bonus


def canonical(label):
    return label.rsplit(':', 1)[-1].strip().lower()


def covered(gold, bindings):
    ids = {canonical(b['lib_id']) for b in bindings}
    if not gold.startswith('@'):
        return canonical(gold) in ids
    rules = {
        '@resistor': r'^(r|r_small|r_us)$', '@capacitor': r'^c($|_)',
        '@ground': r'^(gnd|gn[dap]a|gn[dap]d)$', '@power': r'^(vcc|vdd|vss|vee|\+\d.*v|\-\d.*v)$',
        '@opamp': r'^(lm2904|lm358|lm324|tl07[124]|ne5532|opamp).*',
        '@npn': r'^(2n2222a?|2n3904|bc547.*|q_npn.*|npn)$',
        '@nmos': r'^(2n700[02]|bss138.*|irf.*|q_nmos.*|nmos|eda_nmos)$',
        '@zener': r'^(1n47\d\d[a]?|d_zener.*|zener)$',
        '@connector': r'^(conn_|connector|screw_terminal).*',
        '@microphone': r'^(microphone|mic).*', '@led': r'^led($|_)',
    }
    return any(re.match(rules[gold], label) for label in ids)


class NoDirectLookup:
    """Disable the second lib_id exact path while retaining vector retrieval."""
    def __init__(self, collection):
        self.collection = collection
    def get(self, **kwargs):
        if 'lib_id' in (kwargs.get('where') or {}):
            return {'ids': [], 'metadatas': []}
        return self.collection.get(**kwargs)
    def __getattr__(self, name):
        return getattr(self.collection, name)

