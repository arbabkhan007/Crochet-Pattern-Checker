"""Selected source/count checks for NS-13–17; not physical or comprehensive validation."""
from pathlib import Path
import re
s=(Path(__file__).resolve().parent/'NS13_to_NS17_Editorial_Drafts.md').read_text()
headers=list(re.finditer(r'(?m)^# (?:Part (1[3-7]) of 17 — NS-1[3-7] · |NS 15 \| Interchangeable Christmas Wreath)',s))
assert len(headers)==5,len(headers)
parts=[s[m.start():headers[i+1].start() if i+1<len(headers) else len(s)] for i,m in enumerate(headers)]
a,b,wreath,stocking,goat=parts
# NS-13 assumes the R1 starting ch-3 top is anchor zero and the join is not a new anchor.
line=next(x for x in a.splitlines() if x.startswith('| R2 | [ch 5, skip next st'))
cols=[v.strip() for v in line.strip('|').split('|')]
assert cols[1]==cols[2] and cols[1].count('do not add another joining sl st')==1
seen=[];position=0
for i in range(6):
    skipped=(position+1)%12;position=(position+2)%12;seen.extend([skipped,position])
assert sorted(seen)==list(range(12)) and position==0
assert 'middle treble' in a and 'middle double treble' in a and 'additional to the 35 counted stitches' in a
print('NS-13: six arch transitions consume 12 anchors, returning to start; US/UK R2 text agrees.')
# NS-14 written 32-row ladder and lexical parity under explicit stitch conventions.
rounds={}
for line in b.splitlines():
    if not line.startswith('|'):continue
    c=[v.strip() for v in line.strip('|').split('|')]
    if len(c)<6 or not re.fullmatch(r'R\d+',c[1]):continue
    n=int(c[1][1:]);us,uk=c[2:4];stated=int(c[4].strip('() '));assert n not in rounds
    assert re.sub(r'\bdc\b','tr',us,flags=re.I).lower()==uk.lower(),n
    if n==1:assert us=='Ch 2, 12 dc in ring, sl st to first dc';consumed,produced=0,12
    elif n==2:assert us=='Ch 2, 2 dc in each st around, sl st to first dc';consumed,produced=12,24
    else:
        m=re.fullmatch(r'Ch 2, \[(BO in next st, )?dc in next (?:(\d+) sts|st), 2 dc in next st\] x (\d+), sl st to first (dc|BO)',us,re.I)
        assert m,(n,us)
        bob=int(bool(m[1]));plain=int(m[2] or 1);reps=int(m[3]);assert reps==12
        assert (m[4].lower()=='bo')==bool(bob)
        consumed=(bob+plain+1)*reps;produced=(bob+plain+2)*reps
    assert produced==stated==12*n
    if n>1:assert consumed==rounds[n-1]
    rounds[n]=produced
assert set(rounds)==set(range(1,33))
assert [rounds[n]//6 for n in (14,23,32)]==[28,46,64]
assert 'without working into that st' in b and 'last skip includes the yarn-joining st' in b
assert '## Revision notes — delete before publishing' not in b
print('NS-14: 32 written growth rows, counts and lexical UK parity; border divisibility checked (not physical topology).')
# NS-15: source-only claims and count assumptions, not gauge proof.
assert all(x in wreath for x in ['tube’s **cross-section**','Forty stitches may produce a tube','The 8-stitch DK mini is a very narrow untested tube','### Simple narrow leaves','under two strands of the corresponding foundation chain'])
# NS-16: state and arithmetic checks match the printed text.
assert all(x in stocking for x in ['change back to MC on the final pull-through','Cuff Rnd 1, close to the foundation edge','This joining slip stitch is not a pickup','widest intended wrapped contents'])
assert 'Cuff Rnd 4. Join' not in stocking
assert 5+10+5+3==23 and 4+2+5+2+5+2+3==23 and 4+1+5+1+5+1+3==20
print('NS-16: pickup 23 -> 20 and colour/hanger text; physical heel edge remains untested.')
# NS-17: directions exist in source; semantic/geometry proof out of scope.
assert all(x in goat for x in ['last stitch of Rnd 4, change to warm cream','last stitch of Rnd 5, change to warm cream','do not cinch the five-stitch opening','before closing the final two pairs','washer seats flat','no alternate count is verified'])
print('NS-15/17: selected source fragments present. No full-pattern, material, placement or safety claims.')
