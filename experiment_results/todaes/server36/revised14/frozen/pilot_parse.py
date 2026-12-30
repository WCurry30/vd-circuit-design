"""Single-JSON-fence sensitivity: reuse all responses, issue only unspent generation calls."""
import argparse,json,os,re
from types import SimpleNamespace
import pilot_revised as pilot
from pilot_revised import read,save,R1,FINAL,Meter,analog,rename,MAX_CALLS
from revised_policy import save_rows

BASE=R1/'pilot_live'
ORIGINAL=pilot.obj


def parse(text):
    blocks=re.findall(r'```json\s*(.*?)```',text,flags=re.I|re.S)
    if len(blocks)>1:raise ValueError('ambiguous selection')
    return ORIGINAL(blocks[0] if blocks else text)


def audit():
    records=[];tasks=[]
    for path in sorted(BASE.glob('*/*/planning_*/response.json')):
        t,a,n,_=path.relative_to(BASE).parts
        text=read(path)['choices'][0]['message']['content']
        try:old=ORIGINAL(text)
        except ValueError:old=None
        try:new=parse(text)
        except ValueError:new=None
        if old!=new:
            assert a=='reuse' and old is None and read(path.parent.parent/'result.json')['error']=='cell_selection_failed'
            assert isinstance(new['cells'],list) and set(new['cells'])<=set(pilot.CELLS)
            tasks.append(t)
        records.append(dict(task=t,arm=a,stage=n,original=old is not None,parsed=new is not None,changed=old!=new,cells=json.dumps((new or {}).get('cells'))))
    assert len(records)==sum(v['planning'] for v in read(BASE/'records.json'))
    assert tasks==['eda_007','eda_207']
    return records,tasks


class ContinueMeter(Meter):
    def call(self,task,arm,phase,messages,seed,offline=''):
        assert task in ('eda_007','eda_207') and arm=='reuse'
        if phase=='planning':
            path=BASE/task/arm/'planning_1'
            req=read(path/'request.json');assert req['messages']==messages and req['seed']==seed
            text=read(path/'response.json')['choices'][0]['message']['content']
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])
        assert phase=='generation'
        return super().call(task,arm,phase,messages,seed,offline)


def run(live):
    os.umask(0o077);audit_rows,tasks=audit();old=read(BASE/'meter.json');results=read(BASE/'records.json')
    assert len(old)==45 and len(results)==16 and len(old)+3*len(tasks)<=MAX_CALLS
    root=R1/('parse_live' if live else 'parse_replay');root.mkdir()
    save(root/'protocol.json',dict(parent='pilot_live',original_calls=len(old),extra_cap=3*len(tasks),total_cap=MAX_CALLS,live=live,change='accept a unique fenced JSON object with surrounding prose for both planning arms',affected=tasks))
    if not live:save_rows('selection_parse',audit_rows)
    pilot.obj=parse;meter=ContinueMeter(root,live);meter.log=old.copy()
    try:
        for task in tasks:
            unit=FINAL/'records/units/v4'/task/'1';seed=read(unit/'full/calls/call_01/request.json')['seed']
            folder=root/task/'reuse';history,error=analog(meter,task,'reuse',seed,unit,folder);assert not error and history
            save(folder/'history.json',history)
            row=next(x for x in results if x['task']==task and x['arm']=='reuse')
            assert row['generation']==0
            new=[x for x in meter.log if x['task']==task and x['arm']=='reuse' and x['stage']=='generation']
            assert len(new)==len(history)<=3
            decks=[h['deck'] for h in history];success=history[-1]['passed']
            row.update(live=live,passed=success,error='',generation=len(new),calls=1+len(new),generation_tokens=sum(x['tokens'] for x in new),first_rename=success and len(decks)>1 and rename(decks[0],decks[-1]),last_rename=success and len(decks)>1 and rename(decks[-2],decks[-1]))
            save(folder/'result.json',row);print(task,len(new),flush=True)
        if live:save(root/'records.json',results)
    finally:save(root/'meter_extra.json',meter.log[len(old):])

if __name__=='__main__':
    args=argparse.ArgumentParser();args.add_argument('--finish-unspent',action='store_true');run(args.parse_args().finish_unspent)
