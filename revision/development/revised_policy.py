"""Revision 1: prospective common policy; only diagnostic replay on submission outputs."""
import csv,json,re
from archive import OUT, ROOT, read
from interface_audit import aliases,statements,evaluate_candidate
from shared_spice_evaluator import _sanitize_deck
R1=OUT/'revised1'


def save_rows(name,rows):
    dest=R1/(name+'.csv')
    with dest.open('x',encoding='utf-8-sig',newline='') as fh:
        writer=csv.DictWriter(fh,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)


def heading(text):
    lines=text.splitlines(keepends=True)
    for i,s in enumerate(lines):
        s=s.strip()
        if not s or s.startswith('*'):continue
        nxt=next((x.strip() for x in lines[i+1:] if x.strip() and not x.strip().startswith('*')),'')
        # A C device can have an arbitrary identifier, two nodes and a value.
        # Leave valid device-length statements and continuations alone.
        if nxt and not nxt.startswith('+') and re.fullmatch(r'\.?circuit:?(?:[ \t]+[\w.-]+){0,2}',s,re.I):
            lines[i]='* '+lines[i]
        break
    return ''.join(lines)


def normalize(text,case):
    titled=heading(text)
    try:
        adjusted,renames,reason=aliases(titled,case)
    except ValueError as error:
        return titled,{},'parse: '+str(error)[:120]
    return adjusted,renames,reason


def evaluate_text(text,case,folder):
    # Restrict archived content before passing it to the original simulation contract.
    try:clean=_sanitize_deck(text)
    except ValueError:clean='' # original evaluator reports rejected decks without running ngspice
    for line in clean.splitlines():
        s=line.strip()
        if not s or s.startswith('*'):continue
        if '`' in s or '!' in s or (s.startswith('.') and s.split()[0].lower() not in {'.model','.subckt','.ends','.param','.temp','.option','.options','.title','.circuit','.endcircuit','.probe','.ic','.step','.gnd','.run','.outputs','.ckt','.simulate'}):
            raise ValueError('unsupported directive '+s[:60])
    folder.mkdir(exist_ok=False,parents=True)
    path=folder/'input.cir';path.write_text(text)
    return evaluate_candidate(path,case,folder)
