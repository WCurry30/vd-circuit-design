"""Attribute rankings to semantic and keyword terms for the four newly generated pools."""
from r2_common import R2,TASKS,read,table,score_candidate,CircuitPlannerFinal,parse,encoder
from components import ZeroSemantic


def main():
    planner=CircuitPlannerFinal.__new__(CircuitPlannerFinal);planner.prm_model=encoder();records=[]
    for t in TASKS:
        path=R2/'paired'/t/'full';pool=read(path/'candidates.json');group=[]
        for cand in pool['candidates']:
            k=cand['index'];answer=read(path/f'planning_{k+2}/response.json')['choices'][0]['message']['content'].strip()
            cleaned=planner._clean_and_repair_json(answer);data=parse(cleaned);c=dict(cleaned=cleaned,data=data)
            score=score_candidate(planner,pool['summary'],c);bonus=score_candidate(ZeroSemantic(),'',c)
            assert abs(score-cand['score'])<1e-6
            group.append(dict(task=t,index=k+1,semantic=score-bonus,bonus=bonus,score=score,queries=' | '.join(x['search_query'] for x in data['components'])))
        for r in group:
            r['selected']=r['index']==pool['selected']+1;r['no_bonus']=r is max(group,key=lambda x:x['semantic']);r['two_candidates']=r is max(group[:2],key=lambda x:x['score'])
        records.extend(group)
    table(R2/'rank_audit.csv',records)

if __name__=='__main__':main()
