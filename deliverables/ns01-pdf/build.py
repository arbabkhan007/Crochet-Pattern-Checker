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
text=src.split('# NS-01 · Hamish the Highland Cow',1)[1].split('# Part 02 of 17',1)[0].strip()
for n,f in [('Sans','DejaVuSans.ttf'),('SansBold','DejaVuSans-Bold.ttf'),('Serif','DejaVuSerif.ttf'),('SerifBold','DejaVuSerif-Bold.ttf')]:pdfmetrics.registerFont(TTFont(n,'/usr/share/fonts/truetype/dejavu/'+f))
registerFontFamily('Sans',normal='Sans',bold='SansBold',italic='Sans',boldItalic='SansBold')
W,H=A4; M=48; WIDTH=W-2*M
ink=colors.HexColor('#36312b'); rust=colors.HexColor('#a05638'); muted=colors.HexColor('#796e61'); cream=colors.HexColor('#f8f4ed'); pale=colors.HexColor('#f1e8dc')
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
  c.setFillColor(cream);c.rect(0,0,W,H,fill=1,stroke=0)
  c.setFillColor(rust);c.setFont('SansBold',10);c.drawString(M,H-57,'NOVALITY  /  PATTERN COLLECTION')
  c.setFont('Sans',9);c.drawRightString(W-M,H-57,'NS 01  •  US TERMS')
  c.setFillColor(ink);c.setFont('SerifBold',34);c.drawString(M,H-115,'Hamish')
  c.setFont('Serif',20);c.drawString(M,H-147,'the Highland Cow')
  c.setFillColor(muted);c.setFont('Sans',9);c.drawString(M,H-172,'A SHAGGY LITTLE COMPANION TO CROCHET')
  c.drawImage(str(HERE/'cover.png'),M,155,width=WIDTH,height=H-350, preserveAspectRatio=True,anchor='c',mask='auto')
  c.setFillColor(muted);c.setFont('Sans',7.5);c.drawString(M,138,'AI-generated illustration • not a photograph of a finished sample')
  c.setStrokeColor(colors.HexColor('#d9cbbd'));c.line(M,120,W-M,120)
  c.setFillColor(rust);c.setFont('SansBold',9);c.drawString(M,100,'EDITORIAL WORKING DRAFT')
  c.setFillColor(ink);c.setFont('Sans',8.2);c.drawString(M,83,'Not test-crocheted or certified • Fit and finished size remain unverified')
 else:
  c.setStrokeColor(colors.HexColor('#dfd3c7'));c.line(M,H-38,W-M,H-38);c.line(M,38,W-M,38)
  c.setFont('SansBold',7);c.setFillColor(rust);c.drawString(M,H-29,'NOVALITY  /  HAMISH THE HIGHLAND COW')
  c.setFont('Sans',7);c.setFillColor(muted);c.drawRightString(W-M,H-29,'EDITORIAL WORKING DRAFT')
  c.drawString(M,25,'Not test-crocheted or certified');c.drawRightString(W-M,25,f'NS 01  |  {doc.page}')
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
   out.extend([table(rows),Spacer(1,6)]);continue
  if line.startswith('## '):
   if line=='## Hamish the Highland Cow':i+=1;continue
   out.append(Paragraph(fmt(line[3:]),styles['h2']))
  elif line.startswith('### '):out.append(Paragraph(fmt(line[4:]),styles['h3']))
  elif line.startswith('> '):out.append(Paragraph(fmt(line[2:]),styles['note']))
  elif line.startswith('- '):out.append(Paragraph('&#8226; '+fmt(line[2:]),styles['body']))
  else:out.append(Paragraph(fmt(line),styles['body']))
  i+=1
 doc=Doc(str(HERE/'NS01_Hamish_Editorial.pdf'),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=60,bottomMargin=58,title='Hamish the Highland Cow — Editorial Draft',author='Novality Crochet Studio')
 doc.addPageTemplates(PageTemplate(id='pages',frames=[Frame(M,58,WIDTH,H-118,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=decorate))
 doc.build(out)
if __name__=='__main__':build()
