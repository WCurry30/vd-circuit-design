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
