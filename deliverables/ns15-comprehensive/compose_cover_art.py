"""Overlay a diagrammatic six-petal/three-leaf motif on AI-generated wreath art."""
from pathlib import Path
from PIL import Image,ImageDraw
import math
p=Path(__file__).resolve().parent
im=Image.open(p/'wreath_ai_base.png').convert('RGBA');layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer);cx,cy=265,372
# Diagrammatic leaves then six petals; graphical motif is not a photograph.
def shape(angle,length,width,fill,outline):
 a=math.radians(angle);u=(math.cos(a),math.sin(a));v=(-u[1],u[0]); start=(cx+u[0]*17,cy+u[1]*17);tip=(cx+u[0]*length,cy+u[1]*length)
 pts=[start,(cx+u[0]*length*.45+v[0]*width*.5,cy+u[1]*length*.45+v[1]*width*.5),tip,(cx+u[0]*length*.45-v[0]*width*.5,cy+u[1]*length*.45-v[1]*width*.5)]
 d.polygon(pts,fill=fill);d.line(pts+[start],fill=outline,width=4,joint='curve')
 d.line([start,tip],fill=outline,width=3)
 for z in [.32,.50,.68]:
  px=cx+u[0]*length*z;py=cy+u[1]*length*z;span=width*.23*(1-z)
  d.line([(px-v[0]*span-u[0]*6,py-v[1]*span-u[1]*6),(px,py),(px+v[0]*span-u[0]*6,py+v[1]*span-u[1]*6)],fill=outline,width=2)
for a in [-95,25,145]:shape(a,148,60,(68,109,60,255),(43,70,37,255))
for a in [-90,-30,30,90,150,210]:shape(a,116,78,(168,42,36,255),(106,27,24,255))
d.ellipse((cx-25,cy-25,cx+25,cy+25),fill=(221,173,49,255),outline=(133,96,26,255),width=4)
for a in range(0,360,60):
 t=math.radians(a);x=cx+12*math.cos(t);y=cy+12*math.sin(t);d.ellipse((x-4,y-4,x+4,y+4),fill=(244,205,91,255))
Image.alpha_composite(im,layer).convert('RGB').save(p/'wreath_ai_composite.jpg',quality=92)
