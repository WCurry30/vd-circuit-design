"""Cross-check manually reviewed changes with archived statement diffs."""
from archive import trials, write, deck, OUT, ROOT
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


def main():
    tags = {}
    for line in (ROOT/'revision/todaes/steps.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'): continue
        m,t,r,a,*steps,note = line.split()
        tags[m,'eda_'+t,int(r),a] = steps,note
    summary,changes,pairs=[],[],{}
    for key,f,j,end in sorted(trials()):
        m,t,r,a=key
        if a not in ('full','equal_call'): continue
        n=j['selected_attempt'] or 0
        text=[deck(f,at) for at in j['attempts'][:n]]
        initial=n>1 and rename(text[0],text[-1])
        last=n>1 and rename(text[-2],text[-1])
        if m=='v4':
            p=pairs.setdefault((t,r),dict(task=t,repeat=r))
            p.update({a:bool(n),a+'_exclude_first':bool(n and not initial),a+'_exclude_last':bool(n and not last)})
        if n<=1: continue
        steps,note=tags.pop(key)
        assert len(steps)==n-1,key
        props=dict(model=m,task=t,repeat=r,arm=a)
        for i,(b,c,label) in enumerate(zip(text,text[1:],steps),1):
            assert (not b or not c)==('U' in label),key
            assert (label=='I')==rename(b,c),key
            diff='\n'.join(unified_diff(lines(b),lines(c),n=0,lineterm=''))
            changes.append(dict(**props,transition=f'{i}->{i+1}',label=label,diff=diff,source=str(f.relative_to(ROOT))))
        codes=set(''.join(steps))
        group='missing' if 'U' in codes else 'topology' if 'T' in codes else 'electrical' if 'E' in codes else 'model' if 'M' in codes else 'format' if 'F' in codes else 'name'
        summary.append(dict(**props,passed_at=n,initial_rename=initial,last_rename=last,primary=group,steps=' '.join(steps),note=note,
                            first_measured=(j['attempts'][0]['evaluation'] or {}).get('measured'),final_measured=end['evaluation']['measured']))
    assert not tags and len(pairs)==60 and len(summary)==76
    write('recovery_steps.csv',changes)
    write('recoveries.csv',summary)
    write('old_pairs.csv',list(pairs.values()))
    print(len(changes),Counter((x['arm'],x['primary']) for x in summary))
    for suffix in ('','_exclude_first','_exclude_last'):
        print(suffix,Counter((p['full'+suffix],p['equal_call'+suffix]) for p in pairs.values()))

if __name__=='__main__': main()
