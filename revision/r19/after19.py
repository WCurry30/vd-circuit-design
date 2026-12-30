from chain19 import active,run,time,sys
session,tag,n,phase,name=sys.argv[1:]
while active(session):time.sleep(5)
run('run19',[tag,'live',n,phase],name+'.log')
print('COMPLETE',tag,'live',phase)
