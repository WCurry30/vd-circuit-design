"""Post-hoc requirement strata, paired component scores and fixed-candidate bonus audit."""
from archive import FINAL, read, write, MODELS
from collections import Counter, defaultdict
from statistics import mean
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'experiments/scripts'))
from component50 import score_candidate

# Primary part by the role in the request. Other models mentioned do not change the group.
MAIN = dict(enumerate('Arduino_Nano_Every XIAO-RP2040-DIP OPA1622 BNO08X - TPS63030DSK MDBT50Q-1MV2 RFM95W-915S2 ESP-12F MAX3078E AT24CS01-SSHM nRF54L05_1 MAX3485 Q_NMOS_GDS ESP32-DEVKITC-32D TB6612FNG XIAO-RP2040-DIP Arduino_Nano_Every GL823K J27H002 NE555DR HT42B534-2 WeMos_D1_mini LM7812_TO220 ATtiny1604-SS PN2222A Teensy4.1 LSM6DS3 TLC555xD LM5164DDA'.split(),1))


class ZeroSemantic:
    def semantic_prm_score(self,*args): return 0


def classify(item):
    if not item['id'].startswith('board_test_'):
        return 'function','generic RC' if item['id'].startswith('board') else 'role only'
    part=MAIN[int(item['id'].split('_')[-1])]
    assert part in item['golden_components']
    if part.lower() in item['user_requirement'].lower(): return 'explicit',part
    assert part=='Arduino_Nano_Every' and 'Arduino Nano Every' in item['user_requirement']
    return 'alias','Arduino Nano Every / Arduino_Nano_Every'


def main():
    root=FINAL.parent/'component_studies/component_planning_50'
    tasks=read(root/'statistics/tasks.json')
    grouped={item['id']:classify(item) for item in tasks}
    records={}
    for parent,pattern in [(root/'raw_batches','*/results/*/*/*/record.json'),(FINAL/'component_records','*/*/*/*/record.json')]:
        for f in parent.glob(pattern):
            rec=read(f)
            key=rec['model'],rec['task'],rec['arm']
            assert key not in records
            records[key]=(rec,f)
    assert len(records)==1200
    pairs=[]
    bonus=[]
    for t,(kind,why) in grouped.items():
        layer='board' if t.startswith('board') else 'electrical'
        for model in MODELS:
            full,path=records[model,t,'full']
            props=dict(task=t,model=model,layer=layer,group=kind,evidence=why)
            for arm in ('no_exact_match','no_elaboration','no_rank'):
                other=records[model,t,arm][0]
                x,y=full['component_recall'],other['component_recall']
                pairs.append(dict(**props,ablation=arm,full=x,other=y,delta_pp=100*(x-y),
                                  gained=' '.join(sorted(set(full['matched'])-set(other['matched']))),
                                  lost=' '.join(sorted(set(other['matched'])-set(full['matched'])))))
            plans=read(path.parent/'candidates.json')['candidates']
            valid=[c for c in plans if c['data']]
            assert len(plans)==3
            add={c['index']:score_candidate(ZeroSemantic(),'',c) for c in valid}
            old=max(valid,key=lambda c:c['score'])['index']
            new=max(valid,key=lambda c:c['score']-add[c['index']])['index']
            assert old==full['selected_index']
            known=full['component_recall'] if new==old else records[model,t,'no_rank'][0]['component_recall'] if new==0 else None
            bonus.append(dict(**props,valid=len(valid),bonuses=str(add),different=len(set(add.values()))>1,
                              selected=old,without_bonus=new,changed=old!=new,original=full['component_recall'],without_bonus_recall=known))
    write('component_pairs.csv',pairs)
    write('keyword.csv',bonus)
    stats=[]
    for layer in ('board','electrical'):
        for group in ('all','explicit','alias','function'):
            for arm in ('no_exact_match','no_elaboration','no_rank'):
                subset=[x for x in pairs if x['layer']==layer and x['ablation']==arm and group in ('all',x['group'])]
                if not subset:continue
                d=[x['delta_pp'] for x in subset]
                row=dict(layer=layer,group=group,ablation=arm,tasks=len(d)//6,delta_pp=mean(d),wins=sum(i>0 for i in d),ties=d.count(0),losses=sum(i<0 for i in d))
                stats.append(row)
                print(layer,group,arm,len(d)//6,round(mean(d),3),row['wins'],row['ties'],row['losses'])
    write('component_summary.csv',stats)
    print(sum(i['valid'] for i in bonus),sum(i['different'] for i in bonus),[(i['model'],i['task'],i['without_bonus'],i['without_bonus_recall']) for i in bonus if i['changed']])
    for arm in ('no_elaboration','no_rank'):
        d=defaultdict(list)
        for x in pairs:
            if x['ablation']==arm:d[x['task']].append(x['delta_pp'])
        rank=sorted((round(mean(z),2),k) for k,z in d.items()); print(arm,rank[:2],rank[-2:])

if __name__=='__main__': main()
