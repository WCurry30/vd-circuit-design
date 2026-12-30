"""Post-hoc audit of rejected outputs, never sampling or changing the frozen study."""
import csv
import tempfile
from collections import Counter
from pathlib import Path
import study as s

assert __debug__
s.verify_frozen()
root = s.HOME
active = set(s.cells.ACTIVE)
# Reuse the same exporter and isolated execution. Only omit the active-cell
# distinct-port precondition in a private audit copy. Passive checks still run.
source = (root / 'frozen/cells22.py').read_text()
line = 'if len(set(x.upper() for x in nodes)) != len(nodes):'
assert source.count(line) == 1
source = source.replace(line, 'if name not in ACTIVE and ' + line[3:])
namespace = {}
exec(compile(source, 'ports22_offline_export', 'exec'), namespace)
export = namespace['export']
rows = []
for k,t in s.positions:
    f = root / 'live' / k / t
    history = s.read(f/'history.json')
    selected = s.read(f/'selection.json')
    for n, x in enumerate(history,1):
        result = 'passed' if x['passed'] else 'verification' if x['deck'] else 'execution'
        reason = x['feedback']
        answer = s.read(f/f'generation_{n}/response.json')['choices'][0]['message']['content']
        names = []
        if selected:
            obj = s.cells.parse(answer)
            names = [c['name'] for c in obj['instances']]
        declared = bool(active.intersection(names))
        expanded = bool(active.intersection(e['cell'] for e in x['events']))
        retest = ''
        if 'requires distinct ports for ' in reason and not x['deck']:
            result = 'distinct_ports'
            assert declared
            with tempfile.TemporaryDirectory(dir=root) as temp:
                work = Path(temp)
                try:
                    text, events = export(answer,selected,work)
                except (KeyError,TypeError,ValueError) as e:
                    retest = 'execution_error'
                else:
                    assert events and s.read(work/'equivalent.json')['same']
                    score = s.paired.score2(text,s.CASES[t],work)
                    retest = 'passed' if score['passed'] else 'verification_failed'
        rows.append(dict(k=k,t=t,attempt=n,selected_active=int(bool(active.intersection(selected))),
            declared_active=int(declared),expanded_active=int(expanded),result=result,
            terminal=int(n==len(history)),effective=int(s.read(f/'result.json')['effective']),
            offline_same_response=retest))
assert len(rows)==149
print(Counter(x['result'] for x in rows),Counter(x['offline_same_response'] for x in rows))
for name in ('selected_active','declared_active','expanded_active','offline_same_response'):
    print(name,len(set((x['k'],x['t']) for x in rows if x[name])))
print('passed when permitting shared nodes',[(x['k'],x['t'],x['attempt'],x['effective']) for x in rows if x['offline_same_response']=='passed'])
with (root/'ports.csv').open('x',encoding='utf-8-sig',newline='') as fp:
    w=csv.DictWriter(fp,fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
