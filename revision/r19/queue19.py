from chain19 import active,time,sys,chain
while active(sys.argv[1]):time.sleep(12)
chain(*sys.argv[2:])
