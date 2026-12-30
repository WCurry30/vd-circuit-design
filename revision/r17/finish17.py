"""Resume once the interrupted workers exit, then verify the four-arm batch offline."""
import subprocess, time, sys
from pathlib import Path
here=Path(__file__).resolve().parent
root=here.parents[1]/'experiment_results/todaes/revised17'
while subprocess.run(['tmux','has-session','-t','=eda17_recovery'],capture_output=True).returncode==0:time.sleep(4)
assert 'Traceback' in (root/'recovery.log').read_text()
assert 'VERIFIED v32' in (root/'v32check.log').read_text()
for script,args in [('recover_final17',['--recover']),('isolated17',['qwen38','qwen38_offline']),('report17',['combined']),('terminals17',[]),('index17',[]),('pack17',[])]:
    with (root/f'{script}.log').open('x') as f:
        print('Starting',script,flush=True)
        subprocess.run([sys.executable,'-u','-B',str(here/(script+'.py')),*args],stdout=f,stderr=subprocess.STDOUT,check=True)
print('PACKED')
