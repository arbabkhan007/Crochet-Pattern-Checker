"""Targeted checks for the editorial NS-01–04 revision, not a full validator."""
from pathlib import Path
import re
p=Path(__file__).resolve().parent/'NS01_to_NS04_Editorial_Drafts.md'
s=p.read_text()
parts=re.split(r'(?m)(?=^# (?:NS-01 · |Part \d{2} of 17 — NS-\d{2} · ))',s)[1:]
assert len(parts)==4
coco=parts[3]
def check_round(label,operation,previous,stated):
    pattern=rf'^\| {label} \| {re.escape(operation)} \| \({stated}\) \|'
    assert re.search(pattern,coco,re.M),f'Missing or changed {label}: {operation}'
    repeat=int(operation.rsplit(' x ',1)[1]);inside=operation.split(']')[0].lstrip('[')
    sc=int(re.search(r'(\d+) sc',inside).group(1))
    if 'invdec' in inside: consumed=repeat*(sc+2);produced=repeat*(sc+1)
    else: consumed=repeat*(sc+1);produced=repeat*(sc+2)
    assert (consumed,produced)==(previous,stated)
    print(f'{label}: {consumed} -> {produced}')
for args in [('R4','[2 sc, inc] x 6',18,24),('R5','[3 sc, inc] x 6',24,30),('R6','[4 sc, inc] x 6',30,36),('R10','[7 sc, invdec] x 4',36,32),('R11','[7 sc, inc] x 4',32,36)]:check_round(*args)
legs=coco.split('### 1. Legs - make 4',1)[1].split('### 2. Ears',1)[0]
assert '| R8 | sc in each st around | (9) | all four legs finish here |' in legs
assert not re.search(r'^\| R9 \|',legs,re.M)
assert all(w in coco for w in ('two equal legs on the front half','two on the back half','no leg is crocheted into Rnd 4 or Rnd 5'))
assert not any(w in coco for w in ('join BL1','join FL1','front feet in the air','21 mm up'))
assert 'opposite the first and largest fan' in parts[1]
assert 'change to Yarn A after the round' in parts[0]
assert 'surface-worked on the body tail, not a separate piece' in parts[2]
print('PASS: targeted source fragments and five Coco round transitions; placement is untested.')
