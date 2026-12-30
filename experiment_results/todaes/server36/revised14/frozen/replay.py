"""Paired diagnostic replay of the first non-comment Circuit heading. No API."""
import re
import sys
import subprocess
from archive import ROOT, OUT, CASES, trials, deck, write
sys.path.insert(0, str(ROOT/'revision/r14/development'))
from unified_benchmark import evaluate_candidate
from shared_spice_evaluator import _sanitize_deck


def comment_heading(text):
    lines = text.splitlines(keepends=True)
    for i,line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith('*'):
            continue
        # A real capacitor needs two nodes and a value. Do not consume a
        # continued device line, later prose, or a four-token Circuit device.
        if re.fullmatch(r'\.?circuit:?([ \t]+[\w.-]+)?',s,re.I) or re.fullmatch(r'Circuit: 4\.4V regulated output from 12V supply using 5\.1V Zener reference',s,re.I):
            following = next((x.strip() for x in lines[i+1:] if x.strip() and not x.strip().startswith('*')), '')
            if not following.startswith('+'):
                lines[i] = '* ' + line
                return ''.join(lines)
        break
    return text


def run():
    version = subprocess.check_output(['ngspice','-v'],text=True).splitlines()[1]
    folder = OUT/'replay'/re.search(r'ngspice-\d+',version).group()
    folder.mkdir(exist_ok=True,parents=True)
    (folder/'version.txt').write_text(version+'\n')
    rows = []
    for (m,t,r,arm),base,data,end in trials():
        if arm!='full': continue
        raw = deck(base,end) or ''
        fixed = comment_heading(raw)
        if raw==fixed: continue
        ev = end['evaluation']
        row = dict(model=m,task=t,repeat=r,attempt=end['attempt'],archive=ev['failure_stage'] or 'pass',
                   changed_after_sanitize=_sanitize_deck(raw)!=_sanitize_deck(fixed))
        for key,source in [('original',raw),('heading',fixed)]:
            clean = _sanitize_deck(source)
            for line in clean.splitlines():
                if line.strip().startswith('*'): continue
                if line.strip().startswith('.') and line.split()[0].lower() not in {'.circuit','.endcircuit','.option','.options','.temp','.title'}:
                    raise ValueError(line)
                if '`' in line or '!' in line: raise ValueError(line)
            out = folder/m/t/str(r)/key
            out.mkdir(parents=True,exist_ok=True)
            path = out/'input.cir'
            path.write_text(source)
            result = evaluate_candidate(path,CASES[t],out)
            row[key] = 'pass' if result.passed else result.failure_stage
            row[key+'_measured'] = result.measured
            row[key+'_detail'] = result.detail
        rows.append(row)
    write('heading_replay.csv',rows)
    from collections import Counter
    print(version,len(rows),Counter((x['archive'],x['original'],x['heading']) for x in rows))

if __name__=='__main__': run()
