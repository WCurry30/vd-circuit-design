from pathlib import Path
import time,sys
root=Path('experiment_results/todaes/revised21')
tag=sys.argv[1]
assert tag in ['v32','qwen36','qwen38']
d=root/tag
assert (d/'STOP').is_file()
dst=d/('interrupted_'+str(time.time_ns()))
dst.mkdir()
for p in list((d/'live/main').glob('*/*')):
    if not p.is_dir() or (p/'meter.json').exists():continue
    new=dst/p.relative_to(d/'live')
    new.parent.mkdir(exist_ok=True,parents=True)
    p.rename(new)
(d/'STOP').rename(dst/'STOP')
print(dst.name)
