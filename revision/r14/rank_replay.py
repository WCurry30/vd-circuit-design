"""Offline fixed-pool ranker comparison on a private copy of the submission catalog."""
from archive import ROOT, FINAL, OUT, MODELS, read, write
from pathlib import Path
from collections import Counter
from statistics import mean
import os, sys, re, json, contextlib, argparse

os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',ANONYMIZED_TELEMETRY='False',CUDA_VISIBLE_DEVICES='',OMP_NUM_THREADS='3',MKL_NUM_THREADS='3',TOKENIZERS_PARALLELISM='false')
from components import score_candidate, ZeroSemantic
from component50 import covered
sys.path.insert(0,str(ROOT/'framework'))
from retriever_final_merged import IntelligentRetriever
from sentence_transformers import SentenceTransformer, util


def clean(s):
    return re.sub(r'\s+',' ',re.sub(r'[{}\[\]":,\n]',' ',s)).strip()


def run(encoder):
    retriever=IntelligentRetriever(str(ROOT/'scratch_db'))
    ranker=None
    if encoder=='multi':ranker=retriever.model
    elif encoder=='en':
        repo=Path.home()/'.cache/huggingface/models--sentence-transformers--all-MiniLM-L6-v2'
        ranker=SentenceTransformer(str(repo/'snapshots'/(repo/'refs/main').read_text().strip()))
    elif encoder=='bge_zh':
        repo=Path.home()/'.cache/huggingface/hub/models--BAAI--bge-small-zh-v1.5'
        ranker=SentenceTransformer(str(repo/'snapshots'/(repo/'refs/main').read_text().strip()))
    elif encoder=='bge_en':ranker=SentenceTransformer(str(ROOT/'deps/bge-small-en-v1.5'))
    root=FINAL.parent/'component_studies/component_planning_50'
    paths=list((root/'raw_batches').glob('*/results/*/*/full/record.json'))+list((FINAL/'component_records').glob('*/*/*/full/record.json'))
    assert len(paths)==300
    # Keep model-specific archived retrievals fixed across all rankers. Only
    # query the cloned catalog for unseen strings, saving these completions.
    from collections import defaultdict
    observed=defaultdict(set)
    for f in paths:
        model=read(f)['model']
        for arm in ('full','no_rank','no_elaboration'):
            for entry in read(f.parent.parent/arm/'retrieved.json'):
                hit=entry['result']
                observed[model,entry['query']].add(hit['data']['lib_id'] if hit['status']=='success' else None)
    assert all(len(v)==1 for v in observed.values())
    frozen=OUT/'new_queries.json'
    cache=read(frozen) if frozen.exists() else {}
    if encoder.startswith('bge_'):
        frozen=OUT/('new_queries_'+encoder+'.json')
        if frozen.exists():cache.update(read(frozen))
    def lookup(query):
        if query not in cache:
            result=retriever.search_component(query,expected_query=query)
            cache[query]=result['data']['lib_id'] if result['status']=='success' else None
        return cache[query]
    rows=[]
    for path in sorted(paths):
        old=read(path); obj=read(path.parent/'candidates.json')
        plans=[p for p in obj['candidates'] if p['data']]
        plus=[score_candidate(ZeroSemantic(),'',p) for p in plans]
        if ranker is None:
            semantic=[p['score']-b for p,b in zip(plans,plus)]
        else:
            vec=ranker.encode([obj['summary']]+[clean(p['cleaned']) for p in plans],convert_to_tensor=True,show_progress_bar=False)
            semantic=util.cos_sim(vec[:1],vec[1:])[0].clamp(0,1).tolist()
        for add in (True,False):
            score=[s+(b if add else 0) for s,b in zip(semantic,plus)]
            i=max(range(len(plans)),key=score.__getitem__); chosen=plans[i]
            queries=[c['search_query'] for c in chosen['data']['components']]
            ids=[next(iter(observed[old['model'],q])) if (old['model'],q) in observed else lookup(q) for q in queries]
            fresh=[q for q in queries if (old['model'],q) not in observed]
            bindings=[{'lib_id':x} for x in ids if x]
            matched=[g for g in old['golden_components'] if covered(g,bindings)]
            if encoder=='zh' and add:
                assert chosen['index']==old['selected_index']
                original=read(path.parent/'retrieved.json')
                prior=[x['result']['data']['lib_id'] if x['result']['status']=='success' else None for x in original]
                if prior!=ids or matched!=old['matched']:
                    raise ValueError((str(path),prior,ids,old['matched'],matched))
            words=sorted(set(re.findall(r'\b\w*(?:lm2904|opamp|amplifier|res|mic|speaker|cap)\w*\b',str(chosen['data']['components']).lower())))
            rows.append(dict(model=old['model'],task=old['task'],layer='board' if old['task'].startswith('board') else 'electrical',encoder=encoder,bonus=add,
                             selected=chosen['index'],original=old['selected_index'],semantic=semantic[i],keyword=plus[i],triggers=' '.join(words),
                             recall=len(matched)/len(old['golden_components']),matched=' '.join(matched),queries=json.dumps(list(zip(queries,ids)),ensure_ascii=False),
                             fresh=json.dumps(fresh),scores=json.dumps(dict(zip([p['index'] for p in plans],score)))))
    frozen.write_text(json.dumps(cache,indent=2))
    write('rank_'+encoder+'.csv',rows)
    print(encoder,'unique queries',len(cache),file=sys.stderr)
    for layer in ('board','electrical'):
        on=[x for x in rows if x['layer']==layer and x['bonus']];off=[x for x in rows if x['layer']==layer and not x['bonus']]
        print(layer,len(on),[round(100*mean(x['recall'] for x in s),5) for s in (on,off)],sum(x['selected']!=y['selected'] for x,y in zip(on,off)),Counter(round(x['recall']-y['recall'],5) for x,y in zip(on,off)),file=sys.stderr)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('encoder',choices=['zh','multi','en','bge_en','bge_zh'])
    arg=parser.parse_args().encoder
    with (OUT/('rank_'+arg+'.log')).open('w') as stream, contextlib.redirect_stdout(stream):run(arg)
