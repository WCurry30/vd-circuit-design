from route19 import ROOT,sys,json
import time
for tag in sys.argv[1:]:
    d=ROOT/tag;assert (d/'STOP').exists();dst=d/('interrupted_'+str(time.time_ns()));dst.mkdir()
    for p in list((d/'live').glob('*/*/*')):
        if p.parts[-3] not in ('direct','spicepilot','main','selection') or not p.is_dir() or (p/'meter.json').exists():continue
        new=dst/p.relative_to(d/'live');new.parent.mkdir(exist_ok=True,parents=True);p.rename(new)
    (d/'STOP').rename(dst/'STOP')
    print(dst.name)
