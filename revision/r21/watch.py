import sys,time,subprocess,fcntl
from pathlib import Path
root=Path('experiment_results/todaes/revised21')
tag,session=sys.argv[1:]
while subprocess.run(['tmux','has-session','-t','=eda21_'+session],capture_output=True).returncode==0:
    time.sleep(10)
assert not (root/tag/'STOP').exists() and f'COMPLETE {tag} live' in (root/(session+'.log')).read_text()
with (root/'offline.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    subprocess.run([sys.executable,'-B','-u','revision/r21/patch.py',tag,'replay','3','both' if tag!='qwen38' else 'main'],check=True)
