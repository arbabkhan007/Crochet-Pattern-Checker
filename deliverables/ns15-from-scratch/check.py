"""Limited source and layout checks; not a physical crochet or safety test.
Requires PyMuPDF. Run after build.py.
"""
from pathlib import Path
import re, hashlib
import pymupdf

HERE=Path(__file__).resolve().parent
source=HERE/'NS15_Fresh_Draft.md'
text=source.read_text()
pairs=[]
for line in text.splitlines():
    if not line.startswith('|'):continue
    cells=[x.strip() for x in line.strip('|').split('|')]
    if len(cells)!=3 or cells[0] in ('Size','Step','Mini','Standard','Large') or set(cells[0])<=set('-: '):continue
    pairs.append(cells)
translation={'sc':'dc','hdc':'htr','dc':'tr','tr':'dtr'}
def convert(s):return re.sub(r'\b(?:hdc|sc|dc|tr)\b',lambda m:translation[m.group()],s.lower())
assert len(pairs)==16, f'Unexpected table pair count: {len(pairs)}'
for label,us,uk in pairs:assert convert(us)==uk.lower(), f'US/UK mismatch: {label}'
assert all(x in text for x in ['40 matched pairs','separate closed hanging loop','approximately 90 cm','150–200 g','200–300 g','#NovalityWreath'])
assert 'not test-crocheted' in text.lower()
print('16/16 table instruction pairs match by lexical translation; source SHA256:',hashlib.sha256(source.read_bytes()).hexdigest())
for f in [HERE/'NS15_Fresh_Colour.pdf',HERE/'NS15_Fresh_Printer_Saver.pdf']:
    doc=pymupdf.open(f)
    pages=[p.get_text() for p in doc]
    assert len(doc.get_toc())>0
    assert all(f'NS 15 | {i+1}' in t for i,t in enumerate(pages) if i)
    assert any(all(k in t for k in ['Target tube length','Mini','Standard','Large']) for t in pages)
    assert all('$' not in t and '~' not in t for t in pages)
    for p in doc:
        for x0,y0,x1,y1,content,*_ in p.get_text('blocks'):
            assert 0<=x0<=x1<=p.rect.width and 0<=y0<=y1<=p.rect.height,(f,p.number,content)
            if p.number:assert y1<=45 or y0>=p.rect.height-40 or (y0>45 and y1<p.rect.height-40),(f,p.number,content)
        if 'Printer_Saver' in f.name:
            for draw in p.get_drawings():
                for colour in (draw.get('color'),draw.get('fill')):
                    if colour and len(colour)==3:assert max(colour)-min(colour)<0.001
    print(f.name,len(doc),'pages,',len(doc.get_toc()),'bookmarks; SHA256:',hashlib.sha256(f.read_bytes()).hexdigest())
print('Checks cover text and bounding bands, not full PDF equivalence, construction or safety.')
