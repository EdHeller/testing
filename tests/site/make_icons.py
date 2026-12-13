# Generates the PWA icons into icons/ (run from the repo root: python3 tests/site/make_icons.py).
from PIL import Image, ImageDraw
BG=(30,30,30); BLUE=(14,99,156); FG=(255,255,255)
def draw(size, safe):
    S=size*4  # supersample
    im=Image.new('RGBA',(S,S),BG+(255,))
    d=ImageDraw.Draw(im)
    m=S*(1-safe)/2; w=S*safe   # drawing box (maskable: inside the 80% safe zone)
    d.rounded_rectangle([m,m,m+w,m+w],radius=w*0.18,fill=BLUE)
    # "> _" prompt
    def P(x,y): return (m+w*x,m+w*y)
    t=w*0.085
    d.line([P(.27,.30),P(.52,.50),P(.27,.70)],fill=FG,width=int(t),joint='curve')
    for x,y in (P(.27,.30),P(.52,.50),P(.27,.70)):
        d.ellipse([x-t/2,y-t/2,x+t/2,y+t/2],fill=FG)
    d.rounded_rectangle([*P(.56,.66),*P(.76,.66+0.085)],radius=t/2,fill=FG)
    return im.resize((size,size),Image.LANCZOS)
draw(192,.88).save('icons/icon-192.png')
draw(512,.88).save('icons/icon-512.png')
draw(512,.62).save('icons/icon-maskable-512.png')   # full-bleed background, content inside the safe zone
draw(180,.88).save('icons/apple-touch-icon.png')
