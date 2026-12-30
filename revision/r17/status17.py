import time,json
from pathlib import Path
p=Path('experiment_results/todaes/revised17')
for m in ['v32','qwen38','selection','board']:
 d=p/m;q=list(d.glob('**/request.json'));waiting=[i for i in q if not (i.parent/'response.json').exists()];delay=sorted([(int(time.time()-i.stat().st_mtime),str(i.parent.relative_to(d))) for i in waiting],reverse=True)
 print(m,len(q)-len(waiting),'answers',len(list(d.glob('**/result.json'))),'trials',len(list(d.glob('**/complete.json'))),'plans',len(list(d.glob('**/retry*'))),'retries',len(waiting),'pending',delay[:4]);
for f in p.glob('*STOP'):print(f.name)
