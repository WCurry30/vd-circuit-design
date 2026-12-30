"""Read-only with respect to collectors. Seal only after both isolated replays pass."""
import subprocess, time, sys
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]/'experiment_results/todaes/revised17'
for name,tag in [('v32','v32'),('resume','qwen38')]:
    while True:
        text=(root/f'{name}check.log').read_text()
        assert not (root/'STOP').exists() and 'Traceback (most recent call last)' not in text
        if 'VERIFIED '+tag in text:break
        time.sleep(6)
for script,args in [('report17',['combined']),('terminals17',[]),('index17',[]),('pack17',[])]:
    with (root/f'{script}.log').open('x') as f:
        print('Starting',script,flush=True)
        subprocess.run([sys.executable,'-u','-B',str(here/(script+'.py')),*args],stdout=f,stderr=subprocess.STDOUT,check=True)
print('PACKED')
