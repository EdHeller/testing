import sys, os, glob
sys.path.insert(0, os.path.dirname(__file__))
from pac import read_pac; from huff import decompress
src, dst = sys.argv[1], sys.argv[2]
from collections import Counter
c=Counter()
for p in sorted(glob.glob(os.path.join(src,'packfile*.pac'))):
    pi,es=read_pac(p)
    for e in es:
        data = decompress(e['data'], e['us']) if e['fl']==1 else e['data'][:e['us']]
        name=e['name'].replace('\\','/').lstrip('/')
        out=os.path.join(dst,'%02d'%pi,name)
        os.makedirs(os.path.dirname(out),exist_ok=True)
        open(out,'wb').write(data)
        c[os.path.splitext(name)[1]]+=1
print(c)
