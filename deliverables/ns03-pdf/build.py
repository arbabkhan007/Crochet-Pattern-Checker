"""Build NS-01 from the corrected collection batch. Requires ReportLab and DejaVu fonts."""
from pathlib import Path
import re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Table, TableStyle, Spacer, PageBreak

HERE=Path(__file__).resolve().parent
src=(HERE.parent/'collection-editorial-batches/NS01_to_NS04_Editorial_Drafts.md').read_text()
text=src.split('# Part 03 of 17 — NS-03 · Axel the Axolotl',1)[1].split('# Part 04 of 17',1)[0].strip()
text=text.replace('Editorial working draft — not test-crocheted or certified.', 'Editorial working draft — current revisions not independently tested or certified.')
text=text.replace('About 11.5 cm (4.5 in) tall seated.  About 10 cm (4 in) wide, gill tip to gill tip.  4.3 cm (1.7 in) tail. The head is a near-true sphere at 52 mm wide by 51.6 mm tall.', 'Physical sample length reported by the maker: 8 in (about 20.3 cm). The seated height (about 11.5 cm / 4.5 in), gill span (about 10 cm / 4 in), tail length (about 4.3 cm / 1.7 in) and head size (52 × 51.6 mm) are separate unverified targets. Yarn, hook, measuring points and whether this sample used the current revisions have not been recorded; results may vary.')
text=text.replace('one 25 g ball covers the whole axolotl.', 'Check the amount on a completed sample; coverage of a 25 g ball is not established.')
text=text.replace('Six stitches spans about 27 mm on the 52 mm head - about half the width.', 'At the unverified proposed gauge, six stitches would span about 27 mm; check the face on the actual sample.')
for n,f in [('Sans','DejaVuSans.ttf'),('SansBold','DejaVuSans-Bold.ttf'),('Serif','DejaVuSerif.ttf'),('SerifBold','DejaVuSerif-Bold.ttf')]:pdfmetrics.registerFont(TTFont(n,'/usr/share/fonts/truetype/dejavu/'+f))
registerFontFamily('Sans',normal='Sans',bold='SansBold',italic='Sans',boldItalic='SansBold')
W,H=A4; M=48; WIDTH=W-2*M
ink=colors.HexColor('#243a31'); rust=colors.HexColor('#bd607d'); muted=colors.HexColor('#796e61'); cream=colors.HexColor('#faf2f1'); pale=colors.HexColor('#f1e8dc')
styles={
 'body':ParagraphStyle('body',fontName='Sans',fontSize=9.3,leading=14,spaceAfter=7,textColor=ink,allowWidows=0,allowOrphans=0),
 'note':ParagraphStyle('note',fontName='SansBold',fontSize=9,leading=14,spaceAfter=12,textColor=rust),
 'h2':ParagraphStyle('h2',fontName='SerifBold',fontSize=17,leading=22,spaceBefore=14,spaceAfter=8,textColor=rust,keepWithNext=True),
 'h3':ParagraphStyle('h3',fontName='SansBold',fontSize=11,leading=15,spaceBefore=12,spaceAfter=6,textColor=ink,keepWithNext=True),
 'cell':ParagraphStyle('cell',fontName='Sans',fontSize=8.4,leading=12,textColor=ink),
 'th':ParagraphStyle('th',fontName='SansBold',fontSize=8.4,leading=12,textColor=colors.white),
}
def fmt(s):
 s=escape(s)
 return re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',s)
def table(rows):
 n=len(rows[0]); assert all(len(r)==n for r in rows)
 if n==4: widths=[48,WIDTH-48-48-145,48,145]
 elif n==3:widths=[55,WIDTH-105,50]
 elif n==2:widths=[WIDTH*.30,WIDTH*.70]
 else:widths=[WIDTH/n]*n
 data=[[Paragraph(fmt(v),styles['th' if i==0 else 'cell']) for v in row] for i,row in enumerate(rows)]
 t=Table(data,colWidths=widths,repeatRows=1,splitByRow=1,hAlign='LEFT')
 t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),rust),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,cream]),('LINEBELOW',(0,0),(-1,0),0.5,rust),('LINEBELOW',(0,1),(-1,-1),0.3,colors.HexColor('#e5ddd2')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
 return t
class Doc(BaseDocTemplate):
 def afterFlowable(self,f):
  if isinstance(f,Paragraph) and f.style.name in ('h2','h3'):
   self.n=getattr(self,'n',0)+1;k='section'+str(self.n);self.canv.bookmarkPage(k);self.canv.addOutlineEntry(f.getPlainText(),k,0)
def decorate(c,doc):
 c.saveState()
 if doc.page==1:
  c.setFillColor(colors.HexColor('#f7eeea'));c.rect(0,0,W,H,fill=1,stroke=0)
  c.setFillColor(colors.HexColor('#243a31'));c.rect(0,H-51,W,51,fill=1,stroke=0);c.rect(0,0,W,39,fill=1,stroke=0)
  c.setFillColor(colors.white);c.setFont('SansBold',8);c.drawString(M,H-31,'NOVALITY CROCHET STUDIO');c.setFont('Sans',7);c.drawRightString(W-M,H-31,'ORIGINAL CROCHET PATTERN')
  c.setFont('SansBold',7);c.drawCentredString(W/2,16,'NOVALITY CROCHET STUDIO  ·  NS 03  ·  EDITORIAL DRAFT')
  c.setFillColor(rust);c.roundRect(M,638,150,30,15,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('SansBold',8);c.drawCentredString(M+75,649,'DESIGN CODE  NS 03')
  c.setFillColor(ink);c.setFont('SerifBold',31);c.drawString(M,590,'AXEL');c.setFont('Serif',18);c.drawString(M,561,'the Axolotl')
  c.setStrokeColor(rust);c.setLineWidth(1.6);c.line(M,541,201,541)
  c.setFillColor(colors.HexColor('#645c54'));c.setFont('Sans',8)
  for j,line in enumerate(['A soft pink axolotl with', 'fluffy gills, a round head', 'and a scalloped tail fin.', 'Made in a continuous spiral.']):c.drawString(M,513-j*15,line)
  for j,line in enumerate(['US TERMS','ADVANCED BEGINNER','2.5–3 HOURS / ESTIMATE','SAMPLE LENGTH 8 IN / 20.3 CM']):
   y=420-j*30;c.setFillColor(ink);c.circle(M+4,y+2,4,stroke=0,fill=1);c.setFont('SansBold',7.2);c.drawString(M+16,y,line)
  c.setFillColor(colors.HexColor('#f2dedd'));c.roundRect(M,225,170,68,7,stroke=0,fill=1);c.setFillColor(ink);c.setFont('SansBold',7.5);c.drawString(M+11,274,'ORIGINAL COLOURWAY')
  c.setFont('Sans',7.2);c.drawString(M+11,256,'Pale pink · dark pink');c.drawString(M+11,241,'Worsted / fuzzy · 3.5 mm hook')
  c.setFillColor(colors.HexColor('#fffdfa'));c.roundRect(240,160,313,570,14,fill=1,stroke=0)
  c.drawImage(str(HERE/'cover.png'),250,190,width=293,height=505,preserveAspectRatio=True,anchor='c',mask='auto')
  c.setFillColor(colors.HexColor('#6f6a62'));c.setFont('Sans',6.6);c.drawString(250,175,'AI-GENERATED ILLUSTRATION  ·  NOT A FINISHED SAMPLE')
  c.setStrokeColor(colors.HexColor('#ded1c1'));c.line(M,132,W-M,132);c.setFillColor(ink);c.setFont('SansBold',8);c.drawString(M,114,'EDITORIAL WORKING DRAFT')
  c.setFillColor(colors.HexColor('#645c54'));c.setFont('Sans',7);c.drawString(M,98,'Sample length reported: 8 in. Current revisions and other measurements need testing.')
 else:
  c.setStrokeColor(colors.HexColor('#dfd3c7'));c.line(M,H-38,W-M,H-38);c.line(M,38,W-M,38)
  c.setFont('SansBold',7);c.setFillColor(rust);c.drawString(M,H-29,'NOVALITY  /  AXEL THE AXOLOTL')
  c.setFont('Sans',7);c.setFillColor(muted);c.drawRightString(W-M,H-29,'EDITORIAL WORKING DRAFT')
  c.drawString(M,25,'Current revisions untested; not certified');c.drawRightString(W-M,25,f'NS 03  |  {doc.page}')
 c.restoreState()
def build():
 lines=text.splitlines();out=[Spacer(1,1),PageBreak()];i=0
 while i<len(lines):
  line=lines[i].strip()
  if not line or line=='---':i+=1;continue
  if line.startswith('|'):
   rows=[]
   while i<len(lines) and lines[i].strip().startswith('|'):
    row=[v.strip() for v in lines[i].strip().strip('|').split('|')]
    if not all(re.fullmatch(r'[-: ]+',v or '-') for v in row):rows.append(row)
    i+=1
   if rows[0][0]=='Rnd':
    for r in rows[1:]:r[0]='☐ '+r[0]
   out.extend([table(rows),Spacer(1,6)]);continue
  if line in ('## Instructions','## Finishing & assembly','### 2. Arms & feet - main pink','## Troubleshooting'):out.append(PageBreak())
  if line.startswith('## '):
   if line=='## Axel the Axolotl':i+=1;continue
   out.append(Paragraph(fmt(line[3:]),styles['h2']))
  elif line.startswith('#### '):out.append(Paragraph(fmt(line[5:]),styles['h3']))
  elif line.startswith('### '):out.append(Paragraph(fmt(line.lstrip('#').strip()),styles['h3']))
  elif line.startswith('> '):out.append(Paragraph(fmt(line[2:]),styles['note']))
  elif line.startswith('- '):out.append(Paragraph('&#8226; '+fmt(line[2:]),styles['body']))
  else:out.append(Paragraph(fmt(line),styles['body']))
  i+=1
 doc=Doc(str(HERE/'NS03_Axel_Colour_Editorial.pdf'),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=60,bottomMargin=58,title='Axel the Axolotl — Editorial Draft',author='Novality Crochet Studio')
 doc.addPageTemplates(PageTemplate(id='pages',frames=[Frame(M,58,WIDTH,H-118,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=decorate))
 doc.build(out)
if __name__=='__main__':build()
