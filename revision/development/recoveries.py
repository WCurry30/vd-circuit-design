"""Cross-check manually reviewed changes with archived statement diffs."""
from archive import write, OUT, ROOT
from collections import Counter
from difflib import unified_diff


def lines(text):
    if not text: return ['[missing]']
    return [' '.join(l.split()) for l in text.splitlines() if l.strip() and not l.strip().startswith('*')]


def rename(x,y):
    a,b = lines(x),lines(y)
    if not x or not y or len(a)!=len(b): return False
    for u,v in zip(a,b):
        if u==v: continue
        if u[0] not in 'RCLDQMXVI' or u[0]!=v[0] or u.split()[1:]!=v.split()[1:]: return False
    return a!=b
