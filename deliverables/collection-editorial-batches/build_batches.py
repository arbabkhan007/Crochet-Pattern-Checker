from pathlib import Path
import re,hashlib,json
root=Path(__file__).resolve().parents[2];out=Path(__file__).resolve().parent
source=(out/'source_original.txt').read_text()
parts=re.split(r'(?m)(?=^# (?:NS-01 · |Part \d{2} of 17 — NS-\d{2} · ))',source)[1:]
assert len(parts)==17,len(parts)
def patch(i,old,new):
 assert parts[i-1].count(old)==1,(i,old[:80],parts[i-1].count(old))
 parts[i-1]=parts[i-1].replace(old,new)
patch(1,'buy 50 g to over-stuff the base','buy a margin; stuff the base firmly without forcing stitches apart')
patch(1,'Match the 18 body Rnd-19 stitches one-for-one to the 18 head stitches of Rnd 14, forming a full circular seam around the nub','Pick up head surface fabric at each of the 18 Rnd-14 stitch positions and match them one-for-one to the 18 body Rnd-19 stitches, forming a full circular seam around the nub. Pin the muzzle and neck seam together first to check for possible interference and adjust on a sample')
patch(2,'Check on Pip after Rnd 6 - 36 stitches should measure about 40 mm across a firmly stuffed body. Finished minis are 48-51 mm tall.','On a separate Pip gauge sample, work through Rnd 6 and temporarily stuff to check whether the 36-stitch body is about 40 mm across. This is an untested target. Keep the actual Pip unstuffed until the face is embroidered after Rnd 8. The 48–51 mm finished-height figures are untested estimates.')
patch(4,'Front legs join at Rnd 5 (21 mm up), back at Rnd 4 (17 mm up); work the front legs 9 rounds and the back legs 8.','Front legs join at Rnd 5 and back at Rnd 4; work the front legs 9 rounds and the back legs 8. Pin and assess balance on a sample; round numbers do not establish vertical height.')
patch(7,"Face: insert the safety-eye posts between Rnds 4 and 5 on the broad side, 4-5 stitches apart. Immediately after Rnd 6, LOCK the washers and embroider a small open mouth below; knot and bury the floss ends inside before Rnd 7 begins decreasing. Spud's face is about 27 mm wide, so either 4 or 5 stitches between the eyes fits.","Face: between Rnds 4 and 5 on the broad side, use 4 or 5 unworked stitches between the two eye-post positions as a provisional starting point. Check the spacing and washer fit on a sample before deciding; the original intended spacing and 27 mm face width are unverified. Immediately after Rnd 6, install washers according to their manufacturer and embroider a small open mouth; knot and bury the floss ends inside before Rnd 7 begins decreasing.")
patch(8,'About 10.5 cm (a touch over 4 in) tall seated - 103 mm by the gauge.  12.4 cm (just under 5 in) wingspan. About 5 cm (2 in) tail.','Untested size targets: approximately 10.5 cm seated, 12.4 cm wingspan and 5 cm tail. Measure a completed sample; gauge alone does not establish these dimensions.')
patch(8,'How the size adds up: body Rnd 1-13 is 13 rounds at 4.3 mm each, about 56 mm; head Rnd 1-11 is 11 rounds at 4.3 mm each, about 47 mm; seated together 56 + 47 = 103 mm - about 10.5 cm. Wingspan: 45 + 34 + 45 = 124 mm - just under 12.5 cm. Tail: 12 rounds at 4.3 mm each, about 52 mm - about 5 cm.','Finished height, wingspan and tail length are untested targets. Shaping and joins mean flat row-depth arithmetic does not establish finished dimensions; measure a complete assembled sample.')
patch(8,'Pin the snout centred on Rnds 8-11 of the head, just below the eye line, and sew all the way around.','Pin the snout centred on Rnds 8-11 of the head, just below the eye line. Pin the head and body together before sewing to check that the snout does not obstruct the 18-stitch neck edge; adjust as needed on a sample. Then sew the snout all the way around.')
patch(10,'embroidered face, no safety eyes, no buttons, beads or removable parts.','embroidered face, no safety eyes, buttons or beads; no intentionally detachable parts. Sewn components can detach if seams fail; assess the actual finished item.')
patch(14,'Round N consumes N − 1 old stitches and produces N new stitches in each of 12 repeats.','For growth rounds R2 onward, each repeat of round N consumes N − 1 old stitches and produces N new stitches; R1 is worked into the foundation ring, not the preceding growth round.')
patch(14,'**Not changed — verified correct:** all 32 growth rounds (consumption, production, repeat count and stated totals), the bobble cadence and all three size stops, the border closure at 28 / 46 / 64 scallops, the 5-dc bobble loop count, the increase-column marker route, the ch-2-not-counted join method, the US/UK term pairs, the hook conversion (5 mm = H/8, 5.5 mm = I/9), and the gauge→diameter arithmetic for all three sizes.','**Review note:** Selected growth-round arithmetic and US/UK wording have been checked in a limited model; border closure, loop topology, fit, flatness and full construction remain subject to independent review and sample testing. No blanket verification is claimed.')
patch(17,"Stuffing, three-dimensional shaping and the neck seam change those values, while ears and horns add projection. The source's 16–18 cm overall-height estimate is therefore not supported by gauge arithmetic and must not be advertised as measured size.","Stuffing, three-dimensional shaping and the neck seam change those values, while ears and horns add projection. The 16–18 cm overall-height estimate is an unverified target; the sum of flat row depths neither proves nor disproves it. Do not advertise a measured size without measuring a complete sample.")
from review_ns01_04 import apply
parts=apply(parts)
from review_ns05_08 import apply as apply_05_08
parts=apply_05_08(parts)
from review_ns09_12 import apply as apply_09_12
parts=apply_09_12(parts)
parts[14]=(root/'deliverables/ns15-from-scratch/NS15_Fresh_Draft.md').read_text()
from review_ns13_17 import apply as apply_13_17
parts=apply_13_17(parts)
priority=[
'Muzzle/neck clearance and all leg placements need a made sample.',
'Confirm every mini, facial finish and hat fit; the Pip gauge clarification uses a separate swatch.',
'Check gill symmetry, tail and attachment geometry; one scanned row was unsupported.',
'Revised sewn-on equal legs, balance and all face placement changes require a complete sample.',
'Check eye and beak placement, stuffing and finished size.',
'Hand-check the oval foundation and transitions, base shape and balance.',
'Test the proposed Spud eye spacing and all three designs; the original intended spacing is unknown.',
'Pin snout and neck before sewing; confirm wings, tail and balance on a sample.',
'Hand-check shell/underside joins, clusters and the finished hardware.',
'Assess the sewn head and ears, blanket join and market-specific product safety.',
'The dual-language instruction tables and nose/colour changes require a complete independent review.',
'Independently check repeats, bobbles, joins, shape and stability.',
'Check every ornament and hanger, including count conventions and attachment strength.',
'Limited arithmetic checks do not establish border topology, flatness, opening fit or finished size.',
'The latest 40-stitch rewrite and mini motifs have not been physically tested.',
'Independently test heel turning, pickups, loops and garland assembly.',
'Measure complete assembled animals; test all variants and assembly.'
]
for idx in range(17):
 head,*rest=parts[idx].split('\n',1)
 parts[idx]=head+'\n\n> **Editorial working draft — not test-crocheted or certified.** '+priority[idx]+'\n\n'+(rest[0] if rest else '')
for start,end in [(1,4),(5,8),(9,12),(13,17)]:
 content=f'# Novality pattern collection | NS-{start:02d} to NS-{end:02d}\n\n'
 content+='> **Working editorial drafts, not certified corrected masters.** These patterns contain targeted wording corrections and open review items. No complete physical tests, full-pattern machine proofs, safety certifications or independently established measurements are claimed. Consult `COLLECTION_STATUS.md` before use or publication.\n\n---\n\n'
 content+='\n\n---\n\n'.join(parts[start-1:end]).strip()+'\n'
 path=out/f'NS{start:02d}_to_NS{end:02d}_Editorial_Drafts.md';path.write_text(content)
 print(path.name,'patterns',end-start+1,'sha256',hashlib.sha256(content.encode()).hexdigest())
