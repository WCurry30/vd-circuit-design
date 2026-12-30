"""Paired regressions on submission and pilot traces, with no LLM calls."""
from archive import trials,deck,read
from r2_common import *
from paired_stats import rows
from revised_catalog import covered
from statistics import mean


def main():
    root=R2/'replay';root.mkdir();changes=[];count=0
    for (m,t,r,a),f,j,end in trials():
        for item in j['attempts']:
            text=deck(f,item)
            if not text:continue
            count+=1
            if title(text)==text:continue
            place=root/m/t/str(r)/a/str(item['attempt'])
            before=evaluate_text(normalize(text,CASES[t])[0],CASES[t],place/'before')
            ev=score2(text,CASES[t],place/'after');assert not before.passed
            changes.append(dict(model=m,task=t,repeat=r,arm=a,attempt=item['attempt'],line=text.splitlines()[0],before=before.passed,after=ev['passed']))
    print('old',count,len(changes),flush=True);table(R2/'old_titles.csv',changes)
    for first in ['Loaded n1 n2 1m','Loaded 5.1V Zener 2m ; Reference','Vfilter In 0 DC 5','Lreference A B 1m','Circuit n1 n2 100n','Rfilter in out 1k','Loaded 5.1V Zener Reference\n+ 1m']:
        text=first+'\nR1 n1 n2 1k\n.end';assert normalize(title(text),CASES['eda_009'])[0]==text
    logs=[]
    for row in rows('revised1/pilot_trials.csv'):
        if row['phase']!='parse_live':continue
        f=R1/row['source'];task=row['task'];arm=row['arm']
        for item in read(f/'history.json'):
            n=item['attempt'];text=item['deck'];place=root/'pilot'/task/arm/str(n)
            if not text:continue
            ev=score2(text,CASES[task],place);norm=read(place/'normalization.json')
            if not norm['heading']:assert item['passed']==ev['passed']
            logs.append(dict(task=task,arm=arm,attempt=n,heading=norm['heading'],wiring=' '.join(norm['wiring']),before=item['passed'],after=ev['passed']))
    table(R2/'pilot_replay.csv',logs);print('pilot',len(logs),sum(x['heading'] for x in logs),sum(bool(x['wiring']) for x in logs),flush=True)
    catalog=SharedCatalog();checks=[];lookup=[]
    for row in rows('revised1/component_rows.csv'):
        if row['arm']=='no_exact_match':continue
        f=ROOT/row['source'];gold=read(f)['golden_components'];parts=[]
        for x in read(f.parent/'retrieved.json'):
            q=x['query'];part=catalog.search(q);v=part['data']
            if v:parts.append(v)
            lookup.append(dict(model=row['model'],task=row['task'],arm=row['arm'],query=q,lib=(v or {}).get('lib_id'),route=part['route']))
        recall=mean(int(covered(g,parts)) for g in gold)
        checks.append(dict(model=row['model'],task=row['task'],arm=row['arm'],layer=row['layer'],original=row['original'],frozen1=row['revised'],fresh2=recall))
    table(R2/'lookup.csv',lookup);table(R2/'recall.csv',checks);print('catalog',len(lookup),len(checks))

if __name__=='__main__':main()
