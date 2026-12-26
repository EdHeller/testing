import sys
sys.setrecursionlimit(10000)
def decompress(src, usize):
    pos=0; cnt=0; buf=0
    def byte():
        nonlocal pos
        b=src[pos] if pos<len(src) else 0; pos+=1; return b
    def bit():
        nonlocal cnt,buf
        cnt-=1
        if cnt<0:
            cnt=7; buf=byte()
        return (buf>>cnt)&1
    def bits(n):
        nonlocal cnt,buf
        r=0
        while n>cnt:
            n-=cnt; r|=(buf&((1<<cnt)-1))<<n; buf=byte(); cnt=8
        cnt-=n
        return r|((buf>>cnt)&((1<<n)-1))
    L={};R={}; nxt=[0x100]
    def tree():
        if bit():
            n=nxt[0]; nxt[0]+=1
            L[n]=tree(); R[n]=tree(); return n
        return bits(8)
    root=tree()
    out=bytearray()
    for _ in range(usize):
        n=root
        while n>=0x100: n=R[n] if bit() else L[n]
        out.append(n)
    return bytes(out)
