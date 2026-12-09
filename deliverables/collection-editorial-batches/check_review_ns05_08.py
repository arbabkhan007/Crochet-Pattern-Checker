"""Check selected revision text and counts; not a complete pattern or physical validator."""
from pathlib import Path
import re
p=Path(__file__).resolve().parent/'NS05_to_NS08_Editorial_Drafts.md'
s=p.read_text()
parts=re.split(r'(?m)(?=^# Part \d{2} of 17 — NS-\d{2} · )',s)[1:]
assert len(parts)==4

def has(n,*fragments):
    for f in fragments:assert f in parts[n-5],(n,f)

has(5,'Stuff the body and waist through Rnd 12','without stuffing the head cavity','before Rnd 20','| Closing row | Flatten and sc 6 through both layers | (6) |','eyes about 5 stitch positions apart')
has(6,'join with sc in first body stitch, sc in next 4','work through R9 before placing eyes','34 mm wide by 61 mm long')
has(7,'untested starting targets','The final closing sl st is an additional uncounted join','Rnds 10–11 are not yet worked','4 or 5 unworked stitches between')
has(8,'between Rnds 6 and 7','make the snout in section 2','roughly over Rnds 8–12','not measured elevations')
# Count arithmetic under explicit conventions: sc consumes/produces 1,
# increase consumes 1/produces 2 and decrease consumes 2/produces 1.
for name,start,plain,operation,repeats,expected in [
    ('Duck smaller R20',24,2,'dec',6,18),
    ('Duck smaller R21',18,1,'dec',6,12),
    ('Duck smaller R22',12,0,'dec',6,6),
]:
    consumed=repeats*(plain+2);produced=repeats*(plain+1)
    assert (consumed,produced)==(start,expected)
    print(name,consumed,'->',produced)
# Momo ear: two decreases and one sc; then one decrease and one sc.
assert 2+1+2==5 and 1+1+1==3 and 2+1==3 and 1+1==2
# Sunny: 9 valley sl sts and 9 three-stitch petals, plus an uncounted join.
assert 9+9*3==36 and 9*2==18
# Ember wing: 8 slip-stitch anchors plus 2 shell anchors; outputs 8+2*5.
assert 2+2+4+2==10 and 2+2+4+2*5==18
print('PASS selected source and arithmetic checks; no guarantee of full counts, placement, topology or safety.')
