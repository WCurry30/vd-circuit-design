from pathlib import Path
import sys,subprocess,time,shutil
root=Path('experiment_results/todaes/revised21').resolve()
for session in ('rv32','rq38',sys.argv[1] if len(sys.argv)>1 else 'rq36'):
    while subprocess.run(['tmux','has-session','-t','=eda21_'+session],capture_output=True).returncode==0:
        time.sleep(15)
    assert ' replay\n' in (root/(session+'.log')).read_text()[-100:],session
for name in ('matrix.csv','selection_matrix.csv','aigc55.json','resumed.json'):
    f=root.parent/'revised19'/name
    if not (root/name).exists():shutil.copyfile(f,root/name)
    assert f.read_bytes()==(root/name).read_bytes()
for script in ['merge21','terminal19','details19','diagnostics19','inventory','verify19','pack21']:
    older=script.endswith('19')
    args=[str(root),'combined'] if script=='verify19' else ['../revised21/combined' if older else 'combined']
    path='revision/'+('r19/' if older else 'r21/')+script+'.py'
    print('START',script,flush=True)
    subprocess.run([sys.executable,'-B','-u',path,*args],check=True)
print('COMPLETE')
