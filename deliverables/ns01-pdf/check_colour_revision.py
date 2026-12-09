"""Limited NS-01 arithmetic checks; not a full pattern or physical verification."""
from pathlib import Path
import re
s=(Path(__file__).resolve().parent.parent/'collection-editorial-batches/NS01_to_NS04_Editorial_Drafts.md').read_text()
s=s.split('# NS-01 · Hamish the Highland Cow',1)[1].split('# Part 02 of 17',1)[0]
for name,start,end in [('head','### 1. Head','### 2. Muzzle'),('body','### 3. Body','### 4. Belly')]:
 part=s.split(start,1)[1].split(end,1)[0];prev=None;count=0
 for line in part.splitlines():
  m=re.match(r'^\| R(\d+) \| (.*?) \| \((\d+)\) \|',line)
  if not m:continue
  n=int(m[1]);ins=m[2];stated=int(m[3]);assert n==count+1
  if ins=='6 sc in MR': assert n==1;out=6
  elif ins=='inc in each st around':out=prev*2
  elif ins=='sc in each st around':out=prev
  elif ins=='dec x 6':assert prev==12;out=6
  else:
   r=re.fullmatch(r'\[(?:(\d+) )?sc, (inc|dec)\] x (\d+)',ins);assert r,(name,n,ins)
   plain=int(r[1] or 1);k=int(r[3]);dec=r[2]=='dec';consumed=(plain+(2 if dec else 1))*k;out=(plain+(1 if dec else 2))*k
   assert consumed==prev,(name,n,consumed,prev)
  assert out==stated,(name,n,out,stated);prev=out;count+=1
 assert count=={'head':16,'body':19}[name]
 print(f'{name}: {count} round transitions and stated totals checked')
print('Limited arithmetic only; does not validate other components, geometry, assembly, gauge or safety.')
