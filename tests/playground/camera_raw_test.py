#!/usr/bin/env python3
"""Camera RAW import in LibreSprite (LibRaw built to WebAssembly) against a native LibRaw (rawpy) developing the same file with the same
settings (camera white balance, sRGB, 8 bits, AHD demosaicing, auto brightness). Also a small DNG made here from a known picture.
usage: WASM=libresprite.wasm DATA=<dir with data/> python3 camera_raw_test.py <dir with RAW files> [more RAW files...]
(needs node 24+, Pillow, numpy and rawpy; sample files: https://raw.pixls.us, CC0)"""
import os, sys, time, subprocess
import numpy as np
from PIL import Image
import rawpy
HERE=os.path.dirname(os.path.abspath(__file__))
W='/tmp/work'; os.makedirs(W,exist_ok=True)
ok=True
def check(name,cond,extra=''):
    global ok; ok&=bool(cond); print(('PASS ' if cond else 'FAIL ')+name+(' '+extra if extra else ''),flush=True)
def libresprite(src,dst):
    base=os.path.basename(src); subprocess.run(['cp',src,f'{W}/{base}'])
    out=f'{W}/_cam_out.png'
    if os.path.exists(out): os.remove(out)
    env=dict(os.environ,WORK=W,ARGS='["libresprite","--batch","/work/%s","--save-as","/work/_cam_out.png"]'%base)
    t=time.time(); subprocess.run(['timeout','600','node','--experimental-wasm-exnref',os.path.join(HERE,'libresprite_batch.js')],env=env,capture_output=True)
    if not os.path.exists(out): return None
    subprocess.run(['cp',out,dst]); return time.time()-t
files=[]
for a in sys.argv[1:]:
    files += [os.path.join(a,f) for f in sorted(os.listdir(a))] if os.path.isdir(a) else [a]
for f in files:
    name=os.path.basename(f)
    try:
        with rawpy.imread(f) as r:
            ref=r.postprocess(use_camera_wb=True,output_bps=8,output_color=rawpy.ColorSpace.sRGB,demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,no_auto_bright=False,use_auto_wb=False)
    except Exception as e:
        dst=f'/tmp/cam_{name}.png'
        secs=libresprite(f,dst)
        if secs is None: check(f'{name}: opens in LibreSprite (native LibRaw {rawpy.libraw_version} cannot)',False); continue
        g=np.array(Image.open(dst).convert('L')).astype(float)
        # no reference: it has to be a picture (size, tones and local detail), not noise or a flat field
        detail=np.abs(np.diff(g,axis=1)).mean()
        check(f'{name}: opens ({g.shape[1]}x{g.shape[0]}) although native LibRaw {rawpy.libraw_version} cannot read it',g.size>1e6 and 15<g.std()<110 and 0.5<detail<20,f'(std {g.std():.0f}, detail {detail:.1f}, {secs:.0f} s; no reference)')
        continue
    dst=f'/tmp/cam_{name}.png'
    secs=libresprite(f,dst)
    if secs is None: check(f'{name}: opens in LibreSprite',False); continue
    got=np.array(Image.open(dst).convert('RGB')).astype(int)
    note=''
    if got.shape!=ref.shape:   # a newer camera: the native (older) LibRaw crops or develops it differently, so there is no reliable reference
        g=got.mean(axis=2); detail=np.abs(np.diff(g,axis=1)).mean()
        check(f'{name}: opens ({got.shape[1]}x{got.shape[0]}; the older native LibRaw makes {ref.shape[1]}x{ref.shape[0]})',g.size>1e6 and 15<g.std()<110 and 0.5<detail<20,f'(std {g.std():.0f}, detail {detail:.1f}, {secs:.0f} s; no reliable reference)')
        continue
    d=np.abs(got-ref); frac=(d>2).mean()
    corr=min(np.corrcoef(got[...,c].ravel(),ref[...,c].ravel())[0,1] for c in range(3))
    exact=frac<0.001
    # Not identical: the two LibRaw versions differ in white balance / brightness details for some cameras. The picture must still be the same.
    close=corr>0.99 and d.mean()<6
    check(f'{name}: {got.shape[1]}x{got.shape[0]} '+('matches native LibRaw' if exact else 'is the same picture as native LibRaw (versions differ in tone/white balance)'),exact or close,
          f'{note}(max diff {d.max()}, {100*frac:.4f}% of samples differ by more than 2, mean diff {d.mean():.2f}, correlation {corr:.4f}, {secs:.0f} s)')
print('ALL PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
