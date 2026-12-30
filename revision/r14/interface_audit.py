"""Fixed-deck sensitivity only. Never synthesize missing attempts or rewrite the trial archive."""
import math
import re
import subprocess
import sys
from collections import Counter, defaultdict
from archive import CASES, ROOT, OUT, trials, deck, write
from paired_stats import rows, bootstrap
sys.path.insert(0, str(ROOT / 'revision/r14/development'))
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


def simulate(text,t,folder):
    for line in _sanitize_deck(text).splitlines():
        s=line.strip()
        if not s or s.startswith('*'):continue
        if (s.startswith('.') and s.split()[0].lower()!='.model') or '`' in s or '!' in s:
            raise ValueError('unexpected SPICE directive')
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/'input.cir';path.write_text(text)
    return evaluate_candidate(path,CASES[t],folder)


def paired(label,pairs):
    diff=defaultdict(int); tally=Counter()
    for (t,r),p in pairs.items():
        x,y=p['full'],p['equal_call']
        tally[x,y]+=1; diff[t]+=int(x)-int(y)
    assert len(pairs)==60 and len(diff)==20
    # Under within-task exchangeability, swap all three replicates together.
    null=Counter({0:1})
    for d in diff.values():
        next_null=Counter()
        for v,n in null.items():
            next_null[v+d]+=n;next_null[v-d]+=n
        null=next_null
    observed=abs(sum(diff.values()))
    p_task=sum(n for v,n in null.items() if abs(v)>=observed)/sum(null.values())
    w,l=tally[True,False],tally[False,True]
    p_pair=min(1,2*sum(math.comb(w+l,i) for i in range(min(w,l)+1))/2**(w+l))
    summary=dict(analysis=label,full=w+tally[True,True],control=l+tally[True,True],both=tally[True,True],neither=tally[False,False],
                 winning_tasks=sum(v>0 for v in diff.values()),losing_tasks=sum(v<0 for v in diff.values()),
                 exact_task_swap=p_task,exact_mcnemar_descriptive=p_pair,
                 **bootstrap([(t,100*(int(x['full'])-int(x['equal_call']))) for (t,r),x in pairs.items()]))
    print(label,summary['full'],summary['control'],w,l,summary['winning_tasks'],summary['losing_tasks'],p_task,p_pair)
    return summary,diff


def main():
    assert 'ngspice-36 ' in subprocess.check_output(['ngspice','-v'],text=True)
    archive=rows('old_pairs.csv');matrix={}
    for label,suffix in [('published',''),('exclude_first','_exclude_first'),('exclude_last','_exclude_last')]:
        matrix[label]={(x['task'],int(x['repeat'])):{a:x[a+suffix]=='True' for a in ('full','equal_call')} for x in archive}
    matrix['fixed_decks']=defaultdict(dict)
    changes=[];traces=[];units={}
    for (m,t,r,a),f,j,end in sorted(trials()):
        if m!='v4' or a not in ('full','equal_call'):continue
        accepted=[]; stages=[]
        for attempt in j['attempts']:
            n=attempt['attempt'];text=deck(f,attempt)
            props=dict(task=t,repeat=r,arm=a,attempt=n)
            if not text:
                stages.append('no_deck');continue
            folder=OUT/'interface_replay'/t/str(r)/a/str(n)
            orig=simulate(text,t,folder/'original')
            saved=attempt['evaluation']
            assert orig.passed==saved['passed'] and orig.failure_stage==saved['failure_stage'],(props,orig.failure_stage,saved['failure_stage'])
            amended,mapping,ambiguous=aliases(text,CASES[t])
            new=simulate(amended,t,folder/'aliased') if mapping else orig
            if new.passed:accepted.append(n)
            stages.append('pass' if orig.passed else orig.failure_stage)
            changes.append(dict(**props,original=orig.passed,after=new.passed,old_stage=orig.failure_stage,new_stage=new.failure_stage,
                                aliases=' '.join(f'{k}->{v}' for k,v in mapping.items()),unresolved=ambiguous,measured=new.measured))
        matrix['fixed_decks'][t,r][a]=bool(accepted)
        units[t,r,a]=dict(calls=j['generation_calls'],pass_at=j['selected_attempt'],alias_pass_at=min(accepted) if accepted else None,
                           stages=' '.join(stages),last_detail=((end.get('evaluation') or {}).get('detail') or end.get('failure_stage') or '')[:280])
    summaries=[];task_table={t:dict(task=t) for t in CASES}
    for label,pairs in matrix.items():
        summary,diffs=paired(label,pairs);summaries.append(summary)
        for t,d in diffs.items():task_table[t][label]=d
    for k,pair in matrix['exclude_first'].items():
        t,r=k
        if pair['full']==pair['equal_call']:continue
        winner='full' if pair['full'] else 'equal_call';loser='equal_call' if pair['full'] else 'full'
        winning=units[t,r,winner];losing=units[t,r,loser]
        traces.append(dict(task=t,repeat=r,winner=winner,pass_at=winning['pass_at'],loser_calls=losing['calls'],
                           loser_stages=losing['stages'],loser_failed_short=not losing['pass_at'] and losing['calls']<3,
                           loser_was_renamed=bool(losing['pass_at']),loser_alias_pass_at=losing['alias_pass_at'],last_detail=losing['last_detail']))
    print('decks',len(changes),'renamed',sum(bool(x['aliases']) for x in changes),'ambiguous or absent',sum(bool(x['unresolved']) for x in changes))
    print('short',Counter(x['winner'] for x in traces if x['loser_failed_short']))
    for x in traces:
        if x['loser_alias_pass_at']:print('other arm can pass',x['task'],x['repeat'],x['winner'],x['loser_alias_pass_at'])
    write('interface_attempts.csv',changes);write('discordant_pairs.csv',traces)
    write('paired_sensitivity.csv',summaries);write('task_net_wins.csv',list(task_table.values()))

if __name__=='__main__':main()
