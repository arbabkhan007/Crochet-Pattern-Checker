"""Reference-inspired NS15 PDF editions using the revised draft. Requires reportlab."""
from pathlib import Path
import re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle, CondPageBreak, KeepTogether, Flowable

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SRC=HERE/'NS15_Buyer_Revision.md'
ART=HERE/'cover_yarn_ai.png'
text=SRC.read_text()

# Unicode-capable font family.
fonts='/usr/share/fonts/truetype/dejavu/'
for name,file in [('DV','DejaVuSans.ttf'),('DVB','DejaVuSans-Bold.ttf'),('DS','DejaVuSerif.ttf'),('DSB','DejaVuSerif-Bold.ttf')]:pdfmetrics.registerFont(TTFont(name,fonts+file))
registerFontFamily('DV',normal='DV',bold='DVB',italic='DV',boldItalic='DVB')
W,H=A4;M=50;CW=W-2*M

def inline(t):
 t=escape(t); t=re.sub(r'\*\*(.*?)\*\*',r'<b>\1</b>',t);t=re.sub(r'\*(.*?)\*',r'<i>\1</i>',t)
 return t

def styles(bw):
 fg=colors.black if bw else colors.HexColor('#203d2c');rust=colors.black if bw else colors.HexColor('#aa5429')
 return {
 'body':ParagraphStyle('body',fontName='DV',fontSize=9.3 if bw else 10,leading=12.7 if bw else 14,textColor=colors.black if bw else colors.HexColor('#191919'),spaceAfter=4 if bw else 6),
 'small':ParagraphStyle('small',fontName='DV',fontSize=7.7,leading=11,spaceAfter=4),
 'h2':ParagraphStyle('h2',fontName='DSB',fontSize=15 if bw else 17,leading=18 if bw else 21,textColor=fg,spaceBefore=8 if bw else 13,spaceAfter=5 if bw else 7,keepWithNext=True),
 'h3':ParagraphStyle('h3',fontName='DVB',fontSize=11,leading=15,textColor=rust,spaceBefore=10,spaceAfter=5,keepWithNext=True),
 'h4':ParagraphStyle('h4',fontName='DVB',fontSize=9,leading=13,textColor=fg,spaceBefore=8,spaceAfter=4,keepWithNext=True),
 'cell':ParagraphStyle('cell',fontName='DV',fontSize=8 if bw else 8.2,leading=10.4 if bw else 11,textColor=colors.black),
 'header':ParagraphStyle('header',fontName='DVB',fontSize=8,leading=11,textColor=colors.black if bw else colors.white),
 'note':ParagraphStyle('note',fontName='DVB',fontSize=8.4,leading=12,textColor=colors.black if bw else colors.HexColor('#603e22'),spaceAfter=7),
 }

def table(rows,widths,S,bw):
 data=[[Paragraph(inline(str(v)), S['header'] if i==0 else S['cell']) for v in row] for i,row in enumerate(rows)]
 t=Table(data,colWidths=widths,repeatRows=1,hAlign='LEFT',splitByRow=1)
 cmds=[('SPAN',(1,i),(2,i)) for i,row in enumerate(rows) if i and len(row)==5 and row[1]==row[2]]
 cmds += [('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#c9c9c9')),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),('TOPPADDING',(0,0),(-1,-1),3 if bw else 4),('BOTTOMPADDING',(0,0),(-1,-1),3 if bw else 4)]
 if not bw:cmds += [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#274535')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#faf5ee')])]
 t.setStyle(TableStyle(cmds));return t

def instruction_rows(lines, start):
 """Read one contiguous US/UK instruction table; return rows and next offset."""
 j=start; rows=[['Rnd / step','US terms','UK equivalent','Sts','Note']]
 while j<len(lines):
  m=re.fullmatch(r'\*\*([^*]+)\*\*',lines[j].strip())
  if not m:break
  k=j+1
  while k<len(lines) and not lines[k].strip():k+=1
  if k>=len(lines) or not lines[k].startswith('- **US:**'):break
  us=lines[k].replace('- **US:**','',1).strip();k+=1
  if k>=len(lines) or not lines[k].startswith('- **UK:**'):raise ValueError('missing UK row '+m.group(1))
  uk=lines[k].replace('- **UK:**','',1).strip();k+=1;note=''
  if k<len(lines) and lines[k].startswith('- **Note:**'):note=lines[k].replace('- **Note:**','',1).strip();k+=1
  label=m.group(1);match=re.fullmatch(r'(.*?) — (\d+) stitches',label)
  count=match.group(2) if match else '';label=match.group(1) if match else label
  rows.append(['[ ] '+label,us,uk,count,note])
  while k<len(lines) and not lines[k].strip():k+=1
  j=k
 return rows,j

def instruction_table(rows,S,bw):
 t=table(rows,[65,155,155,34,CW-409],S,bw)
 _,height=t.wrap(CW,H-108)
 if height > H-108-2:raise ValueError(f'Instruction table too tall to keep on one page: {rows[1][0]}, {height:.1f} pt')
 return t,height

class ProcessDiagram(Flowable):
 def __init__(self,bw):
  super().__init__();self.width=CW;self.height=210;self.bw=bw
 def draw(self):
  import math
  c=self.canv;c.setStrokeColor(colors.black if self.bw else colors.HexColor('#294735'));c.setFillColor(colors.black)
  c.setFont('DVB',9);c.drawString(0,196,'Assembly schematics — not to scale')
  # Local section through the tube; two encircling wraps secure a distinct loop.
  c.setFont('DVB',8);c.drawString(0,177,'Hanger: tube section at top')
  c.setLineWidth(1.3);c.ellipse(25,44,115,100,stroke=1,fill=0)
  c.ellipse(47,40,62,104,stroke=1,fill=0);c.ellipse(72,40,87,104,stroke=1,fill=0)
  p=c.beginPath();p.moveTo(54,101);p.curveTo(43,150,97,150,80,101);c.drawPath(p)
  c.circle(68,101,3,stroke=1,fill=0)
  c.setFont('DV',7);c.drawString(103,146,'Closed loop over hook')
  c.line(100,143,84,132);c.drawString(120,107,'Secure wraps at back')
  c.line(118,105,72,101);c.drawString(120,66,'Two wraps around tube')
  c.line(118,68,86,68);c.drawString(25,23,'Leave extra cord for loop, knots and tails.')
  # Six R2 arches connect alternating R1 anchors; arm tips are schematic only.
  cx,cy=367,95;r=26
  c.circle(cx,cy,r,stroke=1,fill=0)
  for k in range(12):
   a=math.pi/2+2*math.pi*k/12
   c.circle(cx+r*math.cos(a),cy+r*math.sin(a),1.2,stroke=1,fill=0)
  for k in range(6):
   a=math.pi/2+2*math.pi*k/6;b=a+math.pi/3;mid=(a+b)/2
   x1,y1=cx+r*math.cos(a),cy+r*math.sin(a);x2,y2=cx+r*math.cos(b),cy+r*math.sin(b)
   path=c.beginPath();path.moveTo(x1,y1);path.curveTo(cx+54*math.cos(a),cy+54*math.sin(a),cx+54*math.cos(b),cy+54*math.sin(b),x2,y2);c.drawPath(path)
   c.line(cx+40.7*math.cos(mid),cy+40.7*math.sin(mid),cx+60*math.cos(mid),cy+60*math.sin(mid))
   c.circle(cx+62*math.cos(mid),cy+62*math.sin(mid),2.5,stroke=1,fill=0)
  c.setFont('DVB',8);c.drawCentredString(cx,177,'Snowflake structure')
  c.setFont('DV',7);c.drawCentredString(cx,19,'R1: 12 anchors; R2: 6 arches')
  c.drawCentredString(cx,7,'R3: 6 picot-tipped arms; follow written instructions')

def flowables(bw):
 S=styles(bw);lines=text.splitlines();st=[PageBreak()];i=0
 while i<len(lines):
  line=lines[i].strip()
  if not line or line=='---':i+=1;continue
  if line.startswith('# '):i+=1;continue
  if line.startswith('> '):st.append(Paragraph(inline(line[2:]),S['note']));i+=1;continue
  if line.startswith('#### '):
   # Reserve space for a following table as well as its heading; no orphan heading.
   k=i+1
   while k<len(lines) and not lines[k].strip():k+=1
   rows,_=instruction_rows(lines,k)
   if len(rows)>1:
    _,height=instruction_table(rows,S,bw)
    st.append(CondPageBreak(height+28))
   st.append(Paragraph(inline(line[5:]),S['h4']));i+=1;continue
  if line.startswith('### '):
   if line.startswith('### Mini decorations'):st.append(CondPageBreak(250))
   # Keep a short section introduction with its immediately following table.
   k=i+1
   while k<len(lines) and not lines[k].startswith('#') and k-i<8:k+=1
   if k<len(lines) and lines[k].startswith('#### '):
    j=k+1
    while j<len(lines) and not lines[j].strip():j+=1
    rows,_=instruction_rows(lines,j)
    if len(rows)>1:
     _,height=instruction_table(rows,S,bw)
     intro=sum(Paragraph(inline(x.strip()),S['body']).wrap(CW,H)[1]+6 for x in lines[i+1:k] if x.strip())
     if height+intro+55 < H-108:st.append(CondPageBreak(height+intro+55))
   st.append(Paragraph(inline(line[4:]),S['h3']));i+=1;continue
  if line.startswith('## '):
   if line == '## Finishing & assembly':st.append(KeepTogether([ProcessDiagram(bw),Spacer(1,8)]))
   if line == '## Instructions':
    # Reserve space for the testing note, section introduction and whole first table.
    j=lines.index('#### Starting ring & tube',i)+1
    while j<len(lines) and not lines[j].strip():j+=1
    rows,_=instruction_rows(lines,j);_,ht=instruction_table(rows,S,bw)
    st.append(CondPageBreak(min(H-110,ht+145)))
   else:st.append(CondPageBreak(64))
   st.append(Paragraph(inline(line[3:]),S['h2']));i+=1;continue
  # Consecutive US/UK row blocks become a repeated-header instruction table.
  if re.fullmatch(r'\*\*[^*]+\*\*',line):
   rows,j=instruction_rows(lines,i)
   if len(rows)>1:
    t,_=instruction_table(rows,S,bw)
    st.append(KeepTogether([t,Spacer(1,7)]));i=j;continue
  # Smaller non-instruction Markdown tables, such as sizes.
  if line.startswith('|') and i+1<len(lines) and lines[i+1].strip().startswith('|---'):
   rows=[]
   while i<len(lines) and lines[i].strip().startswith('|'):
    cols=[v.strip() for v in lines[i].strip().strip('|').split('|')]
    if not all(re.fullmatch(r'[-: ]+',c or '-') for c in cols):rows.append(cols)
    i+=1
   widths=[CW/len(rows[0])]*len(rows[0]);st.append(KeepTogether([table(rows,widths,S,bw),Spacer(1,7)]));continue
  if line.startswith('- '):
   para=Paragraph('&#8226; '+inline(line[2:]),S['body'])
   st.append(KeepTogether([para]) if line.startswith(('- **Mini flower:**','- **Mini snowflake:**','- **Mini bow:**')) else para);i+=1;continue
  if re.match(r'^\d+\. ',line):st.append(Paragraph(inline(line),S['body']));i+=1;continue
  st.append(Paragraph(inline(line),S['body']));i+=1
 return st

def make_cover(c,bw):
 c.saveState()
 if not bw:
  c.setFillColor(colors.HexColor('#f5efe6'));c.rect(0,0,W,H,fill=1,stroke=0)
  c.setFillColor(colors.HexColor('#1f342a'));c.rect(0,H-50,W,50,fill=1,stroke=0)
  c.setFillColor(colors.white);c.setFont('DVB',8);c.drawString(42,H-30,'NOVALITY CROCHET STUDIO');c.setFont('DV',7);c.drawRightString(W-42,H-30,'EDITORIAL DRAFT')
  c.setFillColor(colors.HexColor('#426f4e'));c.roundRect(40,H-205,150,30,15,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('DVB',8);c.drawCentredString(115,H-194,'DESIGN CODE  NS 15')
  c.setFillColor(colors.HexColor('#21382c'));c.setFont('DSB',14);c.drawString(40,H-260,'INTERCHANGEABLE');c.setFont('DS',16);c.drawString(40,H-292,'Christmas Wreath')
  c.setStrokeColor(colors.HexColor('#426f4e'));c.setLineWidth(2);c.line(40,H-310,198,H-310)
  c.setFont('DV',8);c.drawString(40,H-338,'A stuffed ring with');c.drawString(40,H-352,'three removable decorations.')
  for idx,s in enumerate(['US + UK TERMS','BEGINNER','GROWS BY LENGTH','MINI TO LARGE DOOR']):
   y=H-415-idx*29;c.setFillColor(colors.HexColor('#385243'));c.circle(47,y,4,fill=1,stroke=0);c.setFont('DVB',7.4);c.setFillColor(colors.HexColor('#25352c'));c.drawString(64,y-2,s)
  c.setFillColor(colors.white);c.roundRect(238,170,317,450,12,fill=1,stroke=0)
  c.drawImage(ImageReader(str(ART)),247,196,width=299,height=414,preserveAspectRatio=True,anchor='c',mask='auto')
  c.setFillColor(colors.HexColor('#1f342a'));c.roundRect(252,181,103,20,4,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('DVB',7);c.drawCentredString(303.5,188,'AI GENERATED')
  c.setFillColor(colors.HexColor('#6c756c'));c.setFont('DV',7);c.drawString(40,130,'AI-generated yarn illustration — not a photograph of a finished wreath');c.drawString(40,118,'No photographed or test-crocheted sample is shown.')
 else:
  c.setStrokeColor(colors.black);c.rect(40,40,W-80,H-80,fill=0,stroke=1);c.setFillColor(colors.black)
  c.setFont('DVB',9);c.drawString(57,H-72,'NOVALITY CROCHET STUDIO');c.setFont('DV',7);c.drawRightString(W-57,H-72,'PRINTER-SAVER EDITION')
  c.line(57,H-86,W-57,H-86);c.setFont('DVB',10);c.drawString(57,H-165,'DESIGN CODE NS 15')
  c.setFont('DSB',28);c.drawString(57,H-225,'INTERCHANGEABLE');c.setFont('DS',20);c.drawString(57,H-263,'Christmas Wreath')
  c.line(57,H-288,282,H-288);c.setFont('DVB',8);c.drawString(57,H-392,'BLACK + WHITE  ·  PROGRESS BOXES')
  c.setFont('DV',8);c.drawString(57,H-420,'US + UK TERMS  ·  BEGINNER  ·  GROWS BY LENGTH')
  c.drawString(57,H-444,'STANDARD / LARGE AND OPTIONAL MINI')
  c.rect(57,H-550,W-114,65,stroke=1,fill=0);c.setFont('DVB',8);c.drawString(70,H-508,'NAMED ORIGINAL COLOURWAY');c.setFont('DV',7);c.drawString(70,H-529,'WREATH GREEN  ·  POINSETTIA RED  ·  SNOW WHITE  ·  GOLD')
  c.setFont('DVB',8);c.drawString(57,H-600,'ABOUT THIS COMPANION FILE');c.setFont('DV',8);c.drawString(57,H-622,'White backgrounds, progress boxes and no large cover artwork.')
  c.drawString(57,H-639,'The text matches the colour edition; materials and fit remain untested.')
 c.setFillColor(colors.black if bw else colors.HexColor('#43564a'));c.setFont('DVB',8);c.drawString(40 if not bw else 57,100,'EDITORIAL DRAFT — NOT TEST-CROCHETED')
 c.setFont('DV',7);c.drawString(40 if not bw else 57,84,'Dimensions, materials, attachment and safety claims require sample testing.')
 c.restoreState()


class BookmarkDoc(BaseDocTemplate):
 def afterFlowable(self, flowable):
  if isinstance(flowable, Paragraph) and flowable.style.name in ('h2','h3'):
   title=flowable.getPlainText()
   if not hasattr(self,'bookmark_count'):self.bookmark_count=0
   key='section_'+str(self.bookmark_count);self.bookmark_count+=1
   self.canv.bookmarkPage(key)
   self.canv.addOutlineEntry(title,key,level=0,closed=False)

def make_pdf(bw):
 path=HERE/('NS15_Buyer_Revision_Printer_Saver.pdf' if bw else 'NS15_Buyer_Revision_Colour.pdf')
 doc=BookmarkDoc(str(path),pagesize=A4,leftMargin=M,rightMargin=M,topMargin=58,bottomMargin=50,title='NS15 Interchangeable Christmas Wreath — untested editorial draft',author='Novality Store')
 frame=Frame(M,50,CW,H-108,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id='body')
 def page(c,doc):
  if doc.page==1:make_cover(c,bw);return
  c.saveState();c.setFont('DVB',7);c.setFillColor(colors.black if bw else colors.HexColor('#274535'));c.drawString(M,H-34,'NOVALITY CROCHET STUDIO');c.drawRightString(W-M,H-34,'NS 15  ·  EDITORIAL DRAFT'+('  ·  PRINTER SAVER' if bw else ''));c.setStrokeColor(colors.HexColor('#b9b9b9'));c.line(M,H-41,W-M,H-41);c.line(M,39,W-M,39);c.setFont('DV',6.5);c.setFillColor(colors.HexColor('#555555'));c.drawString(M,27,'Not test-crocheted  ·  See safety and terms');c.drawRightString(W-M,27,f'NS 15 | {doc.page}');c.restoreState()
 doc.addPageTemplates(PageTemplate(id='all',frames=[frame],onPage=page));doc.build(flowables(bw));print('wrote',path)
make_pdf(False);make_pdf(True)
