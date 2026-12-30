"""Use the pre-existing board fixture and wiring prompt, with the R17 selected bill of materials."""
from select17 import D,BOARD,Timed,ROOT,OUT,PRO,read,save,fetch,r8_cache,frozen,sys
import r2_board_bound as bridge
assert frozen()==229 and sys.argv[1] in ('run','verify')
verify=sys.argv[1]=='verify'
base=ROOT/'board';target=ROOT/'replay/board' if verify else base
x=read(D/'design.json')['tasks'][BOARD]; src=D/'full'/BOARD/'full'
assert (src.parent/'complete.json').exists() and bridge.REQUEST==PRO['model']
bridge.binding(read(src/'retrieved.json'))

def prepared(meter,t,req,seed,folder,cat):
    assert t==BOARD and req==x['requirement'] and seed==x['seed']
    return read(src/'plan.json'),read(src/'retrieved.json')

def guard(meter,folder,row,req):
    assert row['task']==BOARD and row['arm']=='full' and row['stage']=='generation' and row['ordinal']<=3
    meter.reuse_roots=['revised17/board/board_bound'] if verify else []
    if not verify:
        old=OUT/'revised2/board_bound'/BOARD/'full'/folder.name/'request.json'
        assert not old.is_file() or read(old)!=req
    return fetch(meter,folder,row,req,verify)

original=bridge.save
def save_board(file,obj):
    if file.name=='protocol.json':obj.update(planning_source=str(src.relative_to(OUT)),cap=3,planning_calls=3,scope='R2 fixture, generated connections from R17 Full selection')
    original(file,obj)
bridge.R2=target;bridge.save=save_board;bridge.Ledger=Timed;bridge.plan_full=prepared;bridge.BoardCatalog=lambda:None;r8_cache.restored=guard
target.mkdir(parents=True);bridge.run()
if verify:
    assert (target/'board_bound.csv').read_bytes()==(base/'board_bound.csv').read_bytes()
    for f in target.rglob('pins.json'):assert read(f)==read(base/f.relative_to(target))
