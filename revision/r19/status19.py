import time,json,statistics
from pathlib import Path
r=Path('experiment_results/todaes/revised19')
for x in ('v32','qwen38','qwen36','gpt4o','gpt55'):
 home=r/x;d=home/'live';files=list(d.glob('*/*/*/*/*/request.json'));timing=[json.loads(p.read_text())['seconds'] for p in d.glob('*/*/*/*/*/timing.json')]; pending=sorted([(int(time.time()-f.stat().st_mtime),str(f.parent.relative_to(d))) for f in files if not (f.parent/'response.json').exists()],reverse=True);rts=list(d.glob('*/*/*/*/*/retry*'));print(x,'STOP' if (home/'STOP').exists() else '',len(files)-len(pending),'answers',len(list(d.glob('*/*/*/*/result.json'))),'trials',len(list(d.glob('selection/*/*/meter.json'))),'plans',len(rts),'retries',len(pending),'waiting',pending[:2],round(statistics.mean(timing),2) if timing else 0)
