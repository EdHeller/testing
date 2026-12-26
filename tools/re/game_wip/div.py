import sys,collections,re,subprocess,os,struct
sys.path.insert(0,'/home/user/coropata_port/tools/golden')
os.environ.setdefault('COROPATA_EXE','/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA/coropata.exe')
from b2exe import load_stage
SD='/tmp/claude-0/s/331336060302/scratchpad/extracted_pc/00/data/stage/'
ported=set(int(x) for x in sys.argv[1].split(','))
special={2,3,5,13,21,22,24,25,29,30,32,33,34,36,39,40,41,42,43,47,48,49,50,51,52,53,75,54,55,56,57,58,59,60,61,62,63,69}
env=dict(os.environ,CORO_TEST_DATA=os.getcwd()+'/gtest',CORO_GAME_DIR='/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA')
out=subprocess.run(['/home/user/coropata_port/build/test_game'],capture_output=True,text=True,env=env).stdout
blame=collections.Counter()
for l in out.splitlines():
    m=re.search(r'stage(\d+)\.gtrace\s+(\d+)/300.*divergence: (.*)',l)
    if not m: continue
    n=int(m.group(1))
    objs=load_stage(SD+'stagedata%03d.dat'%n)
    ts=sorted(set(o['type'] for o in objs)&special-ported)
    for t in ts: blame[t]+=1
    print(n,m.group(2),ts,m.group(3)[:60])
print(out.splitlines()[-1])
print(sorted(blame.items(),key=lambda t:-t[1]))
