from chain19 import active,time,ROOT,sys,run
for session in sys.argv[1:]:
    while active(session):time.sleep(20)
    assert 'VERIFIED ' in (ROOT/(session+'.log')).read_text(),session
for task in ['merge19','terminal19','details19','diagnostics19','transport19','verify19','pack19']:
    args=[str(ROOT),'combined'] if task=='verify19' else ['combined']
    run(task,args,'final_'+task+'.log')
print('COMPLETE combined')
