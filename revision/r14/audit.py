"""Trial-level diagnostics. Nonexclusive flags describe observations, not attributed causes."""
import sys,json,re
from collections import Counter
from archive import ROOT, CASES, MODELS, trials, deck, read, write
sys.path.insert(0,str(ROOT/'revision/r14/development'))
from revision_spec import statements

FAMILY={f'eda_{n:03}':name for name,numbers in {
    'amp':[5,6,8,24,201,202], 'bjt':[7,203,204], 'filter':[9,10,27,205,206],
    'zener':[16,207,208], 'led':[37,209,210]}.items() for n in numbers}
BASE=('direct','analogcoder','spicepilot')
POSITION={'X':6,'Q':4,'D':3,'M':5}
MODELS_BY_KIND={'X':{'LM2904'},'D':{'LED','1N4733A'},'Q':{'2N2222'},'M':{'EDA_NMOS'}}


def audit():
    rows=[]; bindings=[]; feedback=[]; controls=[]; zeros=[]
    for (m,t,r,a),f,j,end in sorted(trials()):
        idcols=dict(model=m,task=t,repeat=r,arm=a)
        call=f/'calls/call_01/request.json'; prompt=f/'attempt_1/prompt.json'
        msg=json.dumps(read(call)['messages'] if call.exists() else read(prompt) if prompt.exists() else [])
        if not j['generation_calls']:
            zeros.append(dict(**idcols,error=j.get('preparation_error') or end.get('error'),response_file=(call.parent/'response.json').exists()))
        if a=='equal_call':
            first=read(call); paired=read(f.parent/'full/calls/call_01/request.json')
            assert first==paired and not read(f.parent/'preparation.json')['error']
            n=j['generation_calls']; passed_at=j['selected_attempt']
            later=[read(f/f'calls/call_{i:02}/request.json') for i in range(2,n+1)]
            controls.append(dict(**idcols,cap_old=n,first_pass=passed_at,truncated=not passed_at and n<3,
                                 excess=n-(passed_at or n),later=len(later),drift=sum(q['messages']!=first['messages'] for q in later),cap_new=3))
        if a not in BASE+('full',): continue
        text=deck(f,end); ev=end.get('evaluation') or {}; detail=ev.get('detail') or ''
        status='pass' if j['passed'] else ev.get('failure_stage') or end.get('failure_stage') or 'preparation'
        joint=f/('attempt_'+str(end.get('attempt'))) /'evaluation/joint_evaluation.json'
        structure=read(joint)['structure'] if joint.exists() else {}
        failed=[k for k,v in structure.items() if not v]
        try: parts=statements(text) if text else []
        except ValueError: parts=None
        devices=[]; bad=[]
        for part in parts or []:
            kind=part[0][0]
            if kind not in POSITION:continue
            index=POSITION[kind]
            if len(part)<=index or part[index] not in MODELS_BY_KIND[kind]:bad.append(' '.join(part)[:180]); continue
            devices.append((part[0],part[index],part[1:index]))
        if a=='full' and j['passed']:
            links={b['spice_reference'].upper():b for b in read(f/'component_bindings.json') if b.get('spice_reference')}
            for ref,model,nodes in devices:
                item=links.get(ref,{})
                lib=item.get('library_id') or ''
                bindings.append(dict(**idcols,ref=ref,simulator=model,library=lib,uid=item.get('physical_uid'),
                                     ports=' '.join(nodes),status='unlinked' if not item else 'different' if lib.upper()!=model else 'same'))
        if a=='analogcoder' and not j['passed'] and ev and j['generation_calls']<3:
            feedback.append(dict(**idcols,stopped=j['generation_calls'],unused=3-j['generation_calls'],stage=status,detail=detail))
        rows.append(dict(**idcols,family=FAMILY[t],selected=j['selected_attempt'],status=status,calls=j['generation_calls'],
                         common=all(s in msg for s in ('The shared simulator provides fixed','Acceptance tests','Public topology acceptance scope')),
                         binding_prompt='Physical-to-SPICE bindings' in msg,deck=bool(text),joint=joint.exists(),
                         local_definition='use the fixed model catalog without local model/subcircuit definitions' in detail,
                         parsed=parts is not None and bool(text),bad_slot=bool(bad),flagged_lines=' | '.join(bad),
                         testbench=any(k.startswith('condition_') for k in failed),topology=any(not k.startswith('condition_') for k in failed),
                         failed_checks=' '.join(failed),record=str(f.relative_to(ROOT))))
    assert len(rows)==1440 and len(controls)==60
    for name,data in [('terminal',rows),('bindings',bindings),('feedback',feedback),('budget',controls),('zero_calls',zeros)]:write(name+'.csv',data)
    for a in BASE+('full',):
        group=[x for x in rows if x['arm']==a]; failures=[x for x in group if not x['selected']]
        print(a,len(failures),sum(x['common'] for x in group),sum(x['binding_prompt'] for x in group),{c:sum(x[c] for x in failures) for c in ('deck','parsed','local_definition','bad_slot','joint','testbench','topology')})
    for m in MODELS:
        group=[x for x in rows if x['arm']=='full' and x['model']==m]
        print(m,Counter(x['selected'] for x in group),Counter(x['family'] for x in group if x['selected']),Counter(x['status'] for x in group))
    print('feedback',Counter(x['stopped'] for x in feedback),'budget',[(k,sum(x[k] for x in controls)) for k in ('truncated','excess','later','drift')],sum(x['excess']>0 for x in controls))
    for status in [('same','different','unlinked'),('different',),('unlinked',),('different','unlinked')]:
        print(status,len({(x['model'],x['task'],x['repeat']) for x in bindings if x['status'] in status}))

if __name__=='__main__':audit()
