import sys,re,subprocess
tab={}
for l in open('partfns.txt'):
    f=l.split()
    if len(f)>4 and f[1]=='task' and f[0].isdigit(): tab[int(f[0])]=int(f[f.index("cb")+1],16)
for t in sys.argv[1:]:
    t=int(t); cb=tab[t]
    out=subprocess.run(['python3','lift.py',hex(cb)],capture_output=True,text=True).stdout
    print('== type',t,'cb',hex(cb))
    for l in out.splitlines():
        if re.search(r'\[\(loc_\w+\)\+0x([6-9a-f][0-9a-f])\] =|W\[\(loc_\w+\)\+0x|B\[\(loc_\w+\)\+0x|CreateBody|CreateJoint|CreateShape|\+0x34\] =',l): print(l)
