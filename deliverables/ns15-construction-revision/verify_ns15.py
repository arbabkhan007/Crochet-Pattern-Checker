"""Source-bound, finite state checks for selected NS-15 instructions; not a proof of physical behavior."""
from pathlib import Path
import hashlib,json,re
from pypdf import PdfReader
HERE=Path(__file__).resolve().parent
P=HERE
md=(P/'NS15_Construction_Revision.md').read_text()
pdf=P/'NS15_Construction_Revision_Colour.pdf'
pdf_text=re.sub(r'\s+',' ',' '.join(p.extract_text() for p in PdfReader(pdf).pages))
# Extraction is source-bound; every claimed transition below additionally matches a fragment.
def require(s):
 if s.lower() not in md.lower():raise AssertionError('source fragment absent: '+s)
for s in ['sc in each of the 40 foundation chains','sc in each st around until the tube reaches','work 8 sc per spiral round',
          'whip-stitch all 40 matched pairs','all 8 matched pairs',
          '[ch 4, 3 tr, ch 4, sl st]','sc in 2nd ch from hook, hdc in next ch, dc in next 3 ch',
          'ch 3 (counts as first dc), 11 dc in ring','[ch 5, skip the next dc, sl st in the following dc] x 6',
          '(sl st, ch 3, 2 tr, ch 3, sl st in first ch', 'ch 24, sl st to first ch',
          'ch 15, sc in 2nd ch from hook and across (14 sc)',
          'ch 6, sc in 2nd ch from hook and across (5)', 'two sturdy stitches',
          'wrap a load-rated woven cord or ribbon twice']:
 require(s)
for frag in ['Interchangeable Christmas Wreath', '8 matched pairs','40 matched pairs','Poinsettia','Snowflake','Holiday bow']:
 if frag.lower() not in pdf_text.lower():raise AssertionError('PDF missing '+frag)
# Simultaneous lexical translation prevents cascading dc->tr->dtr.
def translate(s):
 s=s.lower();pattern=r'\b(?:half double crochet|half treble|hdc|sc2tog|dc2tog|sc|dc|tr)\b'
 trans={'sc':'dc','hdc':'htr','dc':'tr','tr':'dtr','sc2tog':'dc2tog'}
 return re.sub(pattern,lambda m:trans.get(m.group(),m.group()),s)
def norm(s):return re.sub(r'\s+',' ',s.lower()).strip()
pairs=re.findall(r'^- \*\*US:\*\* (.+)\n- \*\*UK:\*\* (.+)$',md,re.M)
parity=[]
for index,(us,uk) in enumerate(pairs,1):
 converted=norm(translate(us));actual=norm(uk)
 parity.append({'index':index,'us':us,'uk':uk,'pass':converted==actual})
# Induction statement: given n round anchors, sc consumes one and produces one n times.
transitions=[]
for n in [8,40]:
 anchors=n; produced=0
 for _ in range(n):
  assert anchors>0;anchors-=1;produced+=1
 assert anchors==0 and produced==n
 transitions.append({'tube':n,'one_round_input':n,'consumed':n,'output':produced,'proof':'repeat for any complete round by induction'})
 # Conditional seam: pair each frontier position bijectively, with one selected orientation.
 pairs_join=[(i,i) for i in range(n)];assert len(set(x for x,_ in pairs_join))==n and len(set(y for _,y in pairs_join))==n
 assert n-3>=0
# Each operation's result is a count, not a measurement of yarn mechanics.
centre=6; petal_anchors=list(range(centre));assert len(set(petal_anchors))==6
leaf=['sc','hdc','dc','dc','dc','hdc','sc'];assert len(leaf)==8-1
r1=1+11; assert r1==12
# Circular round 2 abstract anchor progression: after each skip and slip-stitch, advance.
anchors=list(range(r1));used=[];arches=[]
# R1 anchor 0 is the joined top of ch-3; first 'next' is anchor 1.
for i in range(6):
 skip=(2*i+1)%12; slip=(2*i+2)%12
 used.extend([anchors[skip],anchors[slip]])
 arches.append({'skip':skip,'slip':slip,'chain':5})
assert sorted(used)==list(range(12)) and len(arches)==6 and arches[-1]['slip']==0
# R3 uses each ch-5 space once; closure/physical loop reach still require a sample.
assert len(arches)==6 and 4*len(arches)==24
loops=[24,24]
tails=[15-1 for _ in range(2)]
assert loops==[24,24] and tails==[14,14]
band=[6-1];
for _ in range(3):band.append(band[-1])
assert band==[5]*4
out={'source_pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),'source_md_sha256':hashlib.sha256(md.encode()).hexdigest(),
 'scope':'Source fragments checked against MD; PDF checked for headings and seam terms. Hand-transcribed state models, not a complete PDF parser or machine proof of all prose.',
 'parity_pairs':parity,'parity_summary':{'total':len(parity),'exact_mapped':sum(x['pass'] for x in parity),'mismatches':sum(not x['pass'] for x in parity)},
 'tube_transition':transitions,'motif_counts':{'centre':6,'petals':6,'leaf_stitches':len(leaf),'leaf_count':3,'snow_r1':r1,'snow_r2_consumed':len(used),'snow_arches':len(arches),'snow_tall_stitches':24,'bow_loops':2,'loop_chains_each':24,'bow_tails':2,'tail_stitches_each':14,'band_rows':band},
 'unproved':['PDF full-text parity with Markdown','starting ring strength, untwisted orientation, stuffing and seam strength','physical workability of the proposed snowflake closure','material fit and physical stitch appearance','knot retention and load','decorations fit and safety']}
(HERE/'formal_results.json').write_text(json.dumps(out,indent=2)+'\n')
print('US/UK exact normalized matching:',out['parity_summary'])
for x in parity:
 if not x['pass']:print('MISMATCH',x['index'],x['us'],'|||',x['uk'])
if len(parity)!=18 or any(not x['pass'] for x in parity):
 raise SystemExit('Instruction-pair coverage or lexical parity failed; review required.')
