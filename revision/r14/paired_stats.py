"""Paired contrasts, resampling whole requirements with all backbones kept together."""
from archive import OUT, write
from statistics import mean
from random import Random
from collections import defaultdict
import csv


def rows(name):
    with (OUT/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))


def bootstrap(data):
    by_task=defaultdict(list)
    for task,d in data:by_task[task].append(d)
    means=[mean(ds) for _,ds in sorted(by_task.items())]
    random=Random(24031)
    samples=sorted(sum(random.choices(means,k=len(means)))/len(means) for _ in range(10000))
    return dict(tasks=len(means),n=len(data),delta_pp=mean(means),low=samples[249],high=samples[9749],
                better=sum(d>0 for _,d in data),same=sum(d==0 for _,d in data),worse=sum(d<0 for _,d in data))


def rank_stats(encoders,contrasts,output):
    groups=defaultdict(dict)
    for enc in encoders:
        for x in rows('rank_'+enc+'.csv'):
            group=enc+('_on' if x['bonus']=='True' else '_off')
            groups[group][x['task'],x['model']]=x
    summary=[]
    for left,right in contrasts:
        assert len(groups[left])==len(groups[right])==300
        for layer in ['board','electrical']:
            pairs=[(x,groups[right][k]) for k,x in groups[left].items() if x['layer']==layer]
            diff=[(x['task'],100*(float(x['recall'])-float(y['recall']))) for x,y in pairs]
            summary.append(dict(left=left,right=right,layer=layer,changed=sum(x['selected']!=y['selected'] for x,y in pairs),
                                left_pct=100*mean(float(x['recall']) for x,y in pairs),right_pct=100*mean(float(y['recall']) for x,y in pairs),**bootstrap(diff)))
    write(output,summary)


def main():
    rank_stats(['zh','en','multi'],[('zh_on','zh_off'),('en_on','en_off'),('multi_on','multi_off'),('en_on','zh_on'),('en_off','zh_off'),('multi_on','zh_on'),('multi_off','zh_off')],'rank_contrasts.csv')
    counts=[]
    for tag in ('','_exclude_first','_exclude_last'):
        diff=[(x['task'],100*(int(x['full'+tag]=='True')-int(x['equal_call'+tag]=='True'))) for x in rows('old_pairs.csv')]
        counts.append(dict(analysis='archived'+tag,**bootstrap(diff)))
    write('archive_contrasts.csv',counts)

if __name__=='__main__':main()
