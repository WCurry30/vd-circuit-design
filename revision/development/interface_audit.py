"""Fixed-deck sensitivity only. Never synthesize missing attempts or rewrite the trial archive."""
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from archive import CASES, ROOT, OUT, write
from paired_stats import rows, bootstrap
sys.path.insert(0, str(ROOT / 'revision/development'))
from revision_spec import statements
from shared_spice_evaluator import _sanitize_deck
from unified_benchmark import evaluate_candidate


def aliases(text, case):
    # Only fill absent identifiers, with one structurally matching top-level
    # element and no other uses of its reference. No probe insertion or rewiring.
    devices = statements(text)
    names = Counter(x[0] for x in devices)
    ports = {'VCC': ('VCC','0'), 'VDD': ('VCC','0'), 'VEE': ('VEE','0'),
             'VIP': ('INP','0'), 'VIN': ('INN','0'), 'RLOAD': ('OUT','0')}
    required = {k.upper() for check in case['checks'] for field in ('dc_sources','ac_sources','resistances')
                for k in check.get('condition',{}).get(field,{})}
    changes, unresolved = {}, []
    for name in sorted(required):
        if name in names:
            continue
        expected = ports[name]
        found = [d[0] for d in devices if d[0][0]==name[0] and len(d)>=4 and
                 (set(d[1:3])==set(expected) if name=='RLOAD' else tuple(d[1:3])==expected)]
        if len(found)!=1 or names[found[0]]!=1 or found[0] in required:
            unresolved.append(f'{name}={len(found)}')
            continue
        old=found[0]
        if not re.fullmatch('[A-Z][A-Z0-9_]*',old) or old in changes:
            unresolved.append(name+'=unsafe');continue
        if re.search(r'(?i)(?:@|i\(\s*)'+re.escape(old)+r'\b',text):
            unresolved.append(name+'=referenced');continue
        changes[old]=name
    if unresolved: return text,{},' '.join(unresolved)
    amended=text
    for old,new in changes.items():
        amended,n=re.subn(r'(?im)^([ \t]*)'+re.escape(old)+r'(?=[ \t])',r'\g<1>'+new,amended)
        assert n==1
    assert statements(amended)==[[changes.get(d[0],d[0]),*d[1:]] for d in devices]
    return amended,changes,''
