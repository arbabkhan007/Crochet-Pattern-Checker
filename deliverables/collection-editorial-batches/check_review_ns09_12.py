"""Targeted text, anchor arithmetic and lexical checks; not a complete pattern validator."""
from pathlib import Path
import re
p=Path(__file__).resolve().parent
text=(p/'NS09_to_NS12_Editorial_Drafts.md').read_text()
parts=re.split(r'(?m)(?=^# Part \d{2} of 17 — NS-\d{2} · )',text)[1:]
assert len(parts)==4

def counts(instruction):
    tokens=re.findall(r'\(([^()]*)\) in next st|(\d+) sc',instruction)
    consumed=produced=0; clusters=[]
    for fan,plain in tokens:
        if fan:
            cluster=[x.strip() for x in fan.split(',')];assert all(x in ('sc','hdc') for x in cluster)
            consumed+=1;produced+=len(cluster);clusters.append(consumed)
        else:
            n=int(plain);consumed+=n;produced+=n
    return consumed,produced,clusters

small=re.search(r'^\| R5 \| BLO: (.*?) \| \(35\)',parts[0],re.M).group(1)
large=re.search(r'Underside Rnd 8 \(head & flippers\), worked BLO throughout: (.*?) = 53 counted stitches',parts[0]).group(1)
assert counts(small)==(24,35,[3,8,12,18,22]),counts(small)
assert counts(large)==(42,53,[9,18,26,34,42]),counts(large)
# Prior and proposed extra stitch: do not mistake 42 consumed for 41.
old='7 sc, (sc, hdc, hdc, sc) in next st, 8 sc, (sc, hdc, sc) in next st, 7 sc, (sc, hdc, sc) in next st, 8 sc, (sc, hdc, sc) in next st, 7 sc, (sc, hdc, sc) in next st'
assert counts(old)[:2]==(42,53)
assert counts(old+', 1 sc')[:2]==(43,54)
assert 4+4==8 and 24-22+3-1==4
assert 42-42+9-1==8 and 18-9-1==8
print('Shelby small: 24 anchors -> 35; larger revised: 42 -> 53; original larger: 42 -> 53; proposed extra sc: 43 -> 54.')
assert '| R4-18 | sc in each st around (15 rnd) | (12) |' in parts[1]
assert '| R19 | [2 sc, dec] x 3 | (9) |' in parts[1]
assert '| R20 | sc in each st around | (9) |' in parts[1]
assert '| R21 | [sc, dec] x 3 | (6) |' in parts[1]
assert (3*(2+2),3*(2+1))==(12,9) and (3*(1+2),3*(1+1))==(9,6)
assert 12*sum(range(1,21))==2520 and 240+4*3==252
print('Willow ears: 12 -> 9 -> 9 -> 6; blanket 2520 dc and 252 border sc under stated convention.')
# Check each dual-column table pair with simultaneous lexical mapping, not full semantic proof.
trans={'sc2tog':'dc2tog','sc':'dc','dc':'tr'}
def translate(s):return re.sub(r'\b(?:sc2tog|sc|dc)\b',lambda m:trans[m.group()],s.lower())
rows=[]
for section in parts[2:]:
    for line in section.splitlines():
        cols=[x.strip() for x in line.strip().strip('|').split('|')] if line.startswith('|') else []
        if len(cols)==5 and re.match(r'^R\d+(?:-\d+)?$',cols[0]):rows.append(cols)
for label,us,uk,*_ in rows:
    assert translate(us)==uk.lower(),(label,us,uk)
assert len(rows)>=30,len(rows)
print('NS-11/12 dual-language rows:',len(rows),'lexical matches.')
assert 'R15 stitches 13 and 17' in parts[2] and 'not a guarantee of direct vertical alignment' in parts[2]
assert 'if flexible insert fits, place it' in parts[3] and 'do not force it' in parts[3]
print('PASS selected count and wording checks only; no stitch-topology, physical fit or safety guarantee.')
