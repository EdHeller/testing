import sys, os
sys.path.insert(0,'/home/user/coropata_port/tools/re')
os.environ.setdefault('COROPATA_EXE','/tmp/claude-0/s/331336060302/scratchpad/src_pc/COROPATA/coropata.exe')
import rx, struct
N={0x44dd50:'CreateBody',0x44bbb0:'CreateShape',0x44dfc0:'CreateJoint',0x44bd00:'SetMassFromShapes',0x44bf90:'SetXForm',
 0x44de10:'DestroyBody',0x44bc50:'DestroyShape',0x44eef0:'Step',0x458c30:'RevSetMotorSpeed',0x458c50:'RevSetMaxTorque',
 0x455fb0:'PrisSetLimits',0x455f10:'PrisGetTrans',0x458bf0:'RevGetAngle',
 0x40fb90:'BodyDef()',0x40fa90:'CircleDef()',0x40efb0:'PolyDef()',0x405870:'Vec2Set',0x405840:'Vec2(x,y)',0x4734b0:'_allmul',0x4735d0:'_allshr',
 0x40fd40:'SetUserData',0x466670:'spr',0x466570:'spr',0x466630:'spr',0x40f060:'~ShapeDef',0x4720dd:'cookie',0x405830:'Vec2()',
 0x405890:'vadd',0x4058f0:'vsub',0x405950:'smul_v',0x4057f0:'mul',0x406bc0:'div',0x406bf0:'sqrt',0x41e0f0:'dot',0x40fa60:'cross',
 0x415eb0:'MulRv',0x415f50:'MulXv',0x444e10:'MulTXv',0x41e120:'MulTRv',0x415e10:'Mat22Set',0x415f90:'GetWorldPoint',0x408970:'Length',0x4089c0:'Normalize',
 0x40fdd0:'ApplyImpulse',0x40fd60:'ApplyForce',0x406560:'ListenerReset',0x4063f0:'PostStep',0x405f80:'WorldStepGame'}
for l in open(os.path.join(os.path.dirname(__file__),'names.txt')) if os.path.exists(os.path.join(os.path.dirname(__file__),'names.txt')) else []:
    l=l.split('#')[0].split()
    if len(l)>=2: N[int(l[0],16)]=l[1]
def cd(a,n=2000):
    for i in rx.md.disasm(rx.rd(a,n*8),a):
        s='%x: %s %s'%(i.address,i.mnemonic,i.op_str)
        if i.mnemonic=='call':
            try: s+='   ; '+N.get(int(i.op_str,16),'')
            except: pass
        if i.mnemonic=='int3': break
        print(s)
if __name__=='__main__':
    for a in sys.argv[1:]:
        print('=== '+a); cd(int(a,16))
