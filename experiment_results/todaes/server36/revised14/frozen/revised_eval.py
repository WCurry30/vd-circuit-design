"""Retain every old attempt; rerun only changed input pairs on the same simulator."""
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
import json,subprocess
from archive import CASES,trials,deck,ROOT
from recoveries import rename
from paired_stats import rows
from interface_audit import paired
from revised_policy import R1,save_rows,normalize,heading,evaluate_text


def replay(item):
    (m,t,r,a),f,j,end=item
    work=R1/'paired_eval'/m/t/str(r)/a
    key=dict(model=m,task=t,repeat=r,arm=a)
    saved=[];attempts=[];old=[];new=[]
    for att in j['attempts']:
        raw=deck(f,att);ev=att.get('evaluation') or {};n=att['attempt']
        saved.append(raw);passed=bool(ev.get('passed'));old.append(passed)
        status='pass' if passed else ev.get('failure_stage') or 'no_deck'
        row=dict(**key,attempt=n,original=status,replayed=status,revised=status,archive_io_error=False,title=False,renamed='',unresolved='',check='unchanged' if raw else 'missing',source=str(f.relative_to(ROOT)),path=att.get('deck'))
        if raw:
            adjusted,mapping,reason=normalize(raw,CASES[t]);row.update(title=heading(raw)!=raw,renamed=json.dumps(mapping) if mapping else '',unresolved=reason)
            row['archive_io_error']='Errno 17' in str(ev.get('detail'))
            if adjusted!=raw or row['archive_io_error']:
                assert normalize(adjusted,CASES[t])[0]==adjusted
                base=work/str(n)
                before=evaluate_text(raw,CASES[t],base/'original')
                row['replayed']='pass' if before.passed else before.failure_stage
                if row['replayed']!=status and not row['archive_io_error']:raise RuntimeError((key,n,status,row['replayed']))
                after=evaluate_text(adjusted,CASES[t],base/'revised')
                passed=after.passed;row.update(revised='pass' if passed else after.failure_stage,check='paired_resimulation')
        new.append(passed);attempts.append(row)
    assert any(old)==j['passed']
    result=dict(**key,source=str(f.relative_to(ROOT)),calls=j['generation_calls'],changed=sum(x['check']=='paired_resimulation' for x in attempts))
    for label,outcomes in [('original',old),('revised',new)]:
        k=outcomes.index(True) if True in outcomes else None
        result[label]=k is not None;result[label+'_at']=k+1 if k is not None else None
        for suffix,idx in [('first',0),('last',(k or 0)-1)]:
            result[label+'_'+suffix]=k is not None and not(k and rename(saved[idx],saved[k]))
    return result,attempts


def main():
    (R1/'paired_eval').mkdir()
    assert 'ngspice-36 ' in subprocess.check_output(['ngspice','-v'],text=True)
    with ProcessPoolExecutor(3) as pool:records=list(pool.map(replay,trials(),chunksize=4))
    alltrials=[x for x,_ in records];allsteps=[a for _,lst in records for a in lst]
    assert len(alltrials)==1740
    pairs=[];historical={(x['task'],int(x['repeat'])):x for x in rows('old_pairs.csv')}
    for field in ('original','original_first','original_last','revised','revised_first','revised_last'):
        group=defaultdict(dict)
        for x in alltrials:
            if x['model']=='v4' and x['arm'] in ('full','equal_call'):
                key=x['task'],x['repeat'];arm=x['arm'];group[key][arm]=x[field]
                if field.startswith('original'):
                    suffix=field.replace('original','').replace('_','_exclude_')
                    assert str(x[field])==historical[key][arm+suffix]
        pairs.append(paired(field,group)[0])
    summary=[]
    for arm in sorted({x['arm'] for x in alltrials}):
        for model in ['all']+sorted({x['model'] for x in alltrials if x['arm']==arm}):
            sub=[x for x in alltrials if x['arm']==arm and model in ('all',x['model'])]
            summary.append(dict(arm=arm,model=model,n=len(sub),original=sum(x['original'] for x in sub),revised=sum(x['revised'] for x in sub),gained=sum(x['revised'] and not x['original'] for x in sub),lost=sum(x['original'] and not x['revised'] for x in sub),changed_attempts=sum(x['changed'] for x in sub),stop_changed=sum(x['original_at']!=x['revised_at'] for x in sub)))
    print(Counter(x['check'] for x in allsteps))
    for k,v in [('eval_attempts',allsteps),('eval_trials',alltrials),('eval_compare',summary),('paired_compare',pairs)]:save_rows(k,v)

if __name__=='__main__':main()
