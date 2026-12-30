"""Crosswalk keyed by run and task for planning reruns. Separate title diagnostics."""
from archive import CASES,trials,deck,ROOT
from paired_stats import rows
from revised_policy import R1,save_rows,normalize,evaluate_text
import re


def main():
    root=R1/'title_screen';root.mkdir();screen=[]
    for (m,t,r,a),f,j,end in trials():
        for x in j['attempts']:
            text=deck(f,x)
            if not text:continue
            first=text.strip().splitlines()[0].strip()
            if not first or first[0] in '*.' or len(first.split())<4 or not re.search('amplifier|regulator|filter|reference|circuit|stage|loaded',first,re.I):continue
            before=bool((x.get('evaluation') or {}).get('passed'));after=None
            if first in {'Electret Microphone Preamplifier with Gain ~100','Inverting Op-Amp Amplifier with Gain of -5'}:
                path=root/m/t/str(r)/a/str(x['attempt']);clean=normalize(text,CASES[t])[0]
                before=evaluate_text(clean,CASES[t],path/'original').passed
                after=evaluate_text(clean.replace(first,'* '+first,1),CASES[t],path/'commented').passed
            screen.append(dict(model=m,task=t,repeat=r,arm=a,attempt=x['attempt'],first=first,before=before,commented=after,source=str(f.relative_to(ROOT))))
    save_rows('title_screen',screen)
    key=lambda row:(row['model'],row['task'],row['repeat'])
    prep={key(x):x for x in rows('revised1/prep_changes.csv')}
    trials_index=[x for x in rows('revised1/eval_trials.csv') if x['arm']=='full']
    pairs=[]
    for x in trials_index:
        b=prep[key(x)];assert x['original']==b['prior_pass']
        pairs.append(dict(model=x['model'],task=x['task'],repeat=x['repeat'],original=x['original'],fixed_deck=x['revised'],old_stop=x['original_at'],new_stop=x['revised_at'],stop_changed=x['original_at']!=x['revised_at'],prepared=b['prepared'],changed_binding=b['changed'],attempts_replayed=x['changed'],archived=x['source'],binding_source=b['source']))
    assert len(pairs)==len(prep)==360;save_rows('full_crosswalk',pairs)
    artifacts=[]
    for stage,script,outputs,inputs in [
        ('paired_policy','revised_eval','eval_attempts eval_trials eval_compare paired_compare','final/trial_index.csv + todaes/old_pairs.csv'),
        ('fixed_plan','revised_catalog','component_rows component_changes component_compare prep_changes','archived selected plans and prior lookups'),
        ('BGE_sensitivity','revised_rank','revised_rank rank_summary lookup_audit','todaes/rank_bge_{zh,en}.csv + component_rows'),
        ('fixed_deck_KiCad','revised_delivery','roundtrip opamps','165 Full successes + todaes/ground_scope.csv'),
        ('supplemental_units','micro_units','micro_units','blocked capacitor rows of roundtrip.csv'),
        ('module_expansion','check_cells','cells','archived V4 PySpice programs'),
        ('pilot_live','pilot_revised','pilot_live/protocol.json pilot_live/records.json pilot_live/meter.json','archived V4 Full preparation + live SiliconFlow'),
        ('parse_live','pilot_parse','selection_parse parse_live/protocol.json parse_live/records.json parse_live/meter_extra.json','pilot_live + unspent generation attempts only'),
        ('pilot_checks','pilot_audit','pilot_calls pilot_trials pilot_summary pilot_title pilot_attempts pilot_delivery','pilot_live + parse_live'),
        ('rerun_scope','revision_index','full_crosswalk title_screen','eval_trials + prep_changes + archived decks')]:
        for output in outputs.split():
            name=output if output.endswith('.json') else output+'.csv'
            assert (R1/name).is_file()
            artifacts.append(dict(stage=stage,script='source/'+script+'.py',input=inputs,output=name,artifact_parent=str(R1.relative_to(ROOT))))
    save_rows('version_manifest',artifacts);print('artifacts',len(artifacts))

if __name__=='__main__':main()
