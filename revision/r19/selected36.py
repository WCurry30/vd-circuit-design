"""Precompute disjoint selection slots while the main experiment finishes. Each plan creates its own directory exclusively."""
import run19 as r
from chain19 import active
from concurrent.futures import ThreadPoolExecutor
assert active('q36u') and not (r.ROOT/'qwen36/live/selection').exists()
r.init('qwen36','live',r.ROOT/'qwen36/early_catalog')
jobs=[[name,t,['full']] for name in ('full','no_elaboration') for t in r.design]
assert len(list((r.dest/'main/1').glob('*/meter.json')))==20

def handle(job):
    if not active('q36u') or (r.dest/'main/3').exists() and len(list((r.dest/'main/3').glob('*/meter.json')))>=15:return
    r.work(job)
with ThreadPoolExecutor(7) as pool:list(pool.map(handle,jobs))
print('FINISHED',len(list((r.dest/'selection').glob('*/*/meter.json'))))
