import pickle,json,collections
D="cine3/"
tl,scroll,_=pickle.load(open(D+"rec3.pkl","rb"))
calls=pickle.load(open(D+"calls.pkl","rb"))
plan=json.load(open("boot/open300_plan.json")); plan1500=json.load(open("boot/open1500_plan.json"))
plan["obj_pal"]=plan1500["obj_pal"]
END=2161
def bright(v):
    mode=(v>>14)&3; f=min(16,v&31)
    return f if mode==1 else -f if mode==2 else 0
def changes(sel):
    out=[];prev=None
    for f in range(END):
        v=sel(tl[f])
        if v!=prev: out.append([f,v]); prev=v
    return out
timeline={}
for si,nm in ((0,"main"),(1,"sub")):
    timeline[nm]=dict(disp=changes(lambda r:r[si][0]),bld=changes(lambda r:r[si][1]),alpha=changes(lambda r:r[si][2]),bright=changes(lambda r:bright(r[si][4])))
sc=collections.defaultdict(list)
for f,sub,bg,r1 in scroll:
    if f<END: sc[(sub,bg)].append([f,r1&0xffff,(r1>>16)&0xffff])
timeline["scroll"]={f"{'sub' if k[0] else 'main'}{k[1]}":[x for i,x in enumerate(v) if i==0 or v[i-1][1:]!=x[1:]] for k,v in sc.items()}
packs=[];pk={}
spr=collections.defaultdict(list)
for c in calls:
    if not c["push"] or c["f"]>=END or not c["loc"]: continue
    p,e=c["loc"]
    if p not in pk: pk[p]=len(packs); packs.append(p)
    fl=c["fl"]
    spr[c["f"]].append([1 if c["push"][0]>>24==1 else 2,pk[p],e,c["frame"],c["x"],c["y"],(fl&3)|(((fl>>2)&31)<<2)|(((fl>>8)&15)<<7),c["aff"]])
data=dict(plan=plan,end=END,timeline=timeline,packs=packs,sprites={str(f):v for f,v in sorted(spr.items())})
json.dump(data,open("rs/rocketslime-pc/rspc/data/scenes/opening.json","w"),separators=(",",":"))
import os; print(os.path.getsize("rs/rocketslime-pc/rspc/data/scenes/opening.json"),"bytes;",sum(len(v) for v in spr.values()),"sprite records",{k:len(v) for k,v in timeline.items() if k!="scroll"},list(timeline["scroll"]))
