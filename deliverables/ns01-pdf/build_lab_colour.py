"""Build a 12-page printable NS-01 Pattern Lab from the corrected collection draft.

Requires ReportLab and DejaVu. Checkboxes and writing lines are print-only, not PDF form fields.
"""
from pathlib import Path
import re
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import BaseDocTemplate,PageTemplate,Frame,Paragraph,Spacer,Table,TableStyle,PageBreak,Flowable,KeepTogether,Image
P=Path(__file__).resolve().parent
source=(P.parent/'collection-editorial-batches/NS01_to_NS04_Editorial_Drafts.md').read_text().split('# NS-01 · Hamish the Highland Cow',1)[1].split('# Part 02 of 17',1)[0]
for n,f in [('Sans','DejaVuSans.ttf'),('SansBold','DejaVuSans-Bold.ttf'),('Serif','DejaVuSerif.ttf'),('SerifBold','DejaVuSerif-Bold.ttf')]:pdfmetrics.registerFont(TTFont(n,'/usr/share/fonts/truetype/dejavu/'+f))
registerFontFamily('Sans',normal='Sans',bold='SansBold',italic='Sans',boldItalic='SansBold')
W,H=A4;M=42;CW=W-2*M
forest=colors.HexColor('#243a31'); ochre=colors.HexColor('#ba652e'); berry=colors.HexColor('#a3572f'); cream=colors.HexColor('#f6f0e6');black=colors.HexColor('#202c27');rule=colors.HexColor('#d0d9d2')
S={
'body':ParagraphStyle('body',fontName='Sans',fontSize=8.4,leading=12,spaceAfter=5,textColor=black,allowWidows=0,allowOrphans=0),
'small':ParagraphStyle('small',fontName='Sans',fontSize=7.6,leading=10.5,spaceAfter=4,textColor=black),
'h1':ParagraphStyle('h1',fontName='SerifBold',fontSize=22,leading=27,spaceAfter=9,textColor=forest,keepWithNext=True),
'h2':ParagraphStyle('h2',fontName='SansBold',fontSize=10.3,leading=14,spaceBefore=8,spaceAfter=5,textColor=ochre,keepWithNext=True),
'h3':ParagraphStyle('h3',fontName='SansBold',fontSize=9,leading=12,spaceBefore=6,spaceAfter=4,textColor=forest,keepWithNext=True),
'cell':ParagraphStyle('cell',fontName='Sans',fontSize=7.5,leading=10,textColor=black),
'head':ParagraphStyle('head',fontName='SansBold',fontSize=7.5,leading=10,textColor=colors.white),
'card':ParagraphStyle('card',fontName='Sans',fontSize=8.2,leading=12,textColor=black),
}
def f(s):return re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',escape(s))
def para(s,style='body'):return Paragraph(f(s),S[style])
def title(n,t):return para(f'{n}  /  {t}','h1')
def card(h,t):
 data=[[Paragraph(f'<font color="{berry.hexval()}"><b>{escape(h.upper())}</b></font><br/>{f(t)}',S['card'])]]
 x=Table(data,colWidths=[CW]);x.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),cream),('BOX',(0,0),(-1,-1),0.7,rule),('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),('TOPPADDING',(0,0),(-1,-1),8),('BOTTOMPADDING',(0,0),(-1,-1),8)]));return x
def tab(rows):
 n=len(rows[0]);assert all(len(x)==n for x in rows)
 if n==4 and rows[0][0] in ('Rnd','Row'):ws=[45,CW-45-45-136,45,136]
 elif n==4:ws=[CW*.28,CW*.18,CW*.27,CW*.27]
 elif n==3:ws=[55,CW-110,55]
 else:ws=[CW/n]*n
 data=[[Paragraph(f(v),S['head' if j==0 else 'cell']) for v in row] for j,row in enumerate(rows)]
 t=Table(data,colWidths=ws,repeatRows=1,splitByRow=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),forest),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,cream]),('LINEBELOW',(0,1),(-1,-1),.3,rule),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),2.5),('BOTTOMPADDING',(0,0),(-1,-1),2.5)]));return t
def segment(start,end):
 a=source.index(start);b=source.index(end,a) if end else len(source);return source[a:b]
def parse(s):
 lines=s.splitlines();out=[];i=0
 while i<len(lines):
  x=lines[i].strip()
  if not x or x=='---':i+=1;continue
  if x.startswith('|'):
   rows=[]
   while i<len(lines) and lines[i].strip().startswith('|'):
    r=[q.strip() for q in lines[i].strip().strip('|').split('|')]
    if not all(re.fullmatch(r'[-: ]+',q or '-') for q in r):rows.append(r)
    i+=1
   if rows[0][0] in ('Rnd','Row'):
    for r in rows[1:]:r[0]='☐ '+r[0]
   out.extend([tab(rows),Spacer(1,3)]);continue
  if x.startswith('#### '):out.append(para(x[5:],'h3'))
  elif x.startswith('### '):out.append(para(x[4:],'h2'))
  elif x.startswith('## '):out.append(para(x[3:],'h2'))
  elif x.startswith('- '):out.append(para('☐ '+x[2:],'body'))
  elif re.match(r'^\d+\. ',x):out.append(para('☐ '+x,'body'))
  elif x.startswith('> '):out.append(para(x[2:],'small'))
  else:out.append(para(x))
  i+=1
 return out
class Diagram(Flowable):
 def __init__(self):super().__init__();self.width=CW;self.height=110
 def draw(self):
  c=self.canv;c.setStrokeColor(forest);c.setLineWidth(1.1);c.circle(110,56,41);c.circle(110,56,7);c.circle(110,56,19);c.line(110,56,110,75);c.circle(287,56,26);c.ellipse(350,25,435,86)
  c.setFont('SansBold',8);c.setFillColor(forest);c.drawCentredString(110,100,'HEAD / NECK JOIN');c.drawCentredString(360,100,'PIN BEFORE SEWING')
  c.setFont('Sans',7);c.drawCentredString(110,8,'Small closing nub sits inside open neck.');c.drawCentredString(360,8,'Position head, muzzle and legs; check balance.')
class Doc(BaseDocTemplate):
 def afterFlowable(self,o):
  if isinstance(o,Paragraph) and o.style.name=='h1':
   self.i=getattr(self,'i',0)+1;k=f's{self.i}';self.canv.bookmarkPage(k);self.canv.addOutlineEntry(o.getPlainText(),k,0)
def deco(c,d):
 if d.page==1:
  c.saveState()
  c.setFillColor(cream);c.rect(0,0,W,H,stroke=0,fill=1)
  c.setFillColor(forest);c.rect(0,H-51,W,51,stroke=0,fill=1);c.rect(0,0,W,39,stroke=0,fill=1)
  c.setFillColor(colors.white);c.setFont('SansBold',8);c.drawString(M,H-31,'NOVALITY CROCHET STUDIO')
  c.setFont('Sans',7);c.drawRightString(W-M,H-31,'PATTERN LAB  /  DRAFT VERIFICATION')
  c.setFont('SansBold',7);c.drawCentredString(W/2,16,'NOVALITY CROCHET STUDIO  ·  NS 01  ·  EDITORIAL DRAFT')
  c.setFillColor(ochre);c.roundRect(M,638,150,30,15,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('SansBold',8);c.drawCentredString(M+75,649,'DESIGN CODE  NS 01')
  c.setFillColor(forest);c.setFont('SerifBold',31);c.drawString(M,590,'HAMISH');c.setFont('Serif',18);c.drawString(M,561,'the Highland Cow')
  c.setStrokeColor(ochre);c.setLineWidth(1.6);c.line(M,541,201,541)
  c.setFillColor(colors.HexColor('#645c54'));c.setFont('Sans',8)
  for j,line in enumerate(['A shaggy Highland character', 'with a broad oat-cream muzzle', 'and a ginger fringe. Made in', 'pieces and pinned into place.']):c.drawString(M,513-j*15,line)
  for j,line in enumerate(['US TERMS','INTERMEDIATE','6–8 HOURS  /  ESTIMATE','ABOUT 15 CM  /  UNTESTED']):
   y=420-j*30;c.setFillColor(forest);c.circle(M+4,y+2,4,stroke=0,fill=1);c.setFont('SansBold',7.2);c.drawString(M+16,y,line)
  c.setFillColor(colors.HexColor('#f1dfcd'));c.roundRect(M,225,174,68,7,stroke=0,fill=1)
  c.setFillColor(forest);c.setFont('SansBold',7.5);c.drawString(M+11,274,'ORIGINAL COLOURWAY')
  c.setFont('Sans',7.2);c.drawString(M+11,256,'Ginger · oat · chocolate · rust');c.drawString(M+11,241,'Worsted / aran · 3.5 mm hook')
  c.setFillColor(colors.HexColor('#fffdfa'));c.roundRect(240,160,313,570,14,fill=1,stroke=0)
  c.drawImage(str(P/'cover.png'),250,190,width=293,height=505,preserveAspectRatio=True,anchor='c',mask='auto')
  c.setFillColor(colors.HexColor('#6f6a62'));c.setFont('Sans',6.6);c.drawString(250,175,'AI-GENERATED ILLUSTRATION  ·  NOT A FINISHED SAMPLE')
  c.setStrokeColor(colors.HexColor('#ded1c1'));c.line(M,132,W-M,132)
  c.setFillColor(forest);c.setFont('SansBold',8);c.drawString(M,114,'DRAFT TO VERIFY ON YOUR YARN')
  c.setFillColor(colors.HexColor('#645c54'));c.setFont('Sans',7);c.drawString(M,98,'Not test-crocheted or certified. Fit, quantities and finished size need a sample.')
  c.drawRightString(W-M,65,'1/12');c.restoreState();return
 c.saveState();c.setStrokeColor(rule);c.line(M,H-36,W-M,H-36);c.line(M,37,W-M,37)
 c.setFont('SansBold',7);c.setFillColor(forest);c.drawString(M,H-27,'NOVALITY  /  PATTERN LAB');c.setFont('Sans',7);c.drawRightString(W-M,H-27,'NS 01  •  DRAFT VERIFICATION')
 c.setFillColor(colors.HexColor('#66736c'));c.drawString(M,24,'SOURCE  /  NS-01 editorial draft  •  print-only checkboxes');c.drawRightString(W-M,24,f'{d.page}/12');c.restoreState()
def build():
 pages=[]
 pages.append([Spacer(1,1)])
 pages.append([title('01','Pattern Check'),para('Before committing yarn, make a small test piece and record a complete sample. A count check is not a test of fabric, strength or safety.'),card('Estimate — not measured','Yarn and stuffing amounts are planning estimates. Weigh and measure the completed piece, including fringe, seam tails and optional accessories.'),Spacer(1,10),para('☐  Swatch in your yarn and hook; measure stitch and round gauge.','body'),para('☐  Measure the stuffed head and body; check the muzzle clears the eyes and neck seam.'),para('☐  Pin both pairs of legs and test balance before sewing. Check seam coverage, fringe knots and scarf fit.'),para('☐  Assess eyes, washers, seams and loose parts for intended and foreseeable use. This is not a hanging design; no hanger strength is claimed.'),Spacer(1,12),card('Critical safety','Plastic eyes and yarn knots can detach. No finished item is established as compliant with a toy-safety standard. The maker or seller must assess applicable requirements before supply.'),Spacer(1,15),para('SAMPLE LOG','h2'),para('Yarn / batch: ___________________________________   Hook: ______________'),para('First test date: __________________   Changes to try: ________________________'),para('________________________________________________________________________')])
 pages.append([title('02','Before You Begin'),para('MATERIALS & TOOLS  /  CHECK AS YOU GATHER','h2')]+parse(segment('## Materials','## Gauge & size'))+[card('Accessories & variants','Optional: Yarn D scarf or tartan ribbon; cream belly patch. The shortened front-leg option is written on page 8. There is no separate mini or hanging hardware.'),Spacer(1,5)]+parse(segment('## Abbreviations (US terms)','## Techniques used')))
 pages.append([title('03','Gauge & Size Lab'),para('The written starting gauge is 11 US sc × 12 rounds over 5 cm / 2 in in Yarn A. Treat it as a reference, not a guarantee of finished size. Use a hook that produces fabric without visible gaps.'),para('☐  Make a sufficiently large spiral swatch in the intended yarn and hook. Lay it flat without stretching. Count stitches and rounds across a measured span, then calculate per 5 cm.'),para('☐  Make and measure a head and body before and after stuffing. Record width, height and circumference; pin the assembled pose and measure the sitting height again.'),card('Verify on swatch','For an approximately circular cross-section, estimated diameter = circumference ÷ π (about 3.14). Flattening, stuffing and irregular shapes make this only an approximation; measure the actual piece.'),Spacer(1,8),para('SIZE REFERENCE  /  TARGETS ONLY','h2'),tab([['Version','Yarn / hook','Eyes','Height target'],['Wee','DK / 2.75 mm','8–9 mm','~12 cm / 4.7 in'],['Classic','Worsted / 3.5 mm','12 mm','~15 cm / 6 in'],['Cuddle','Bulky / 5.0 mm','16–18 mm','~21 cm / 8.3 in']]),Spacer(1,10),para('Stitches per 5 cm: ________   Rounds per 5 cm: ________   Hook: ________'),para('Head width before / after stuffing: __________ / __________ cm'),para('Body width before / after stuffing: __________ / __________ cm'),para('Sitting height after assembly: __________ cm    Total yarn used: __________ g'),card('Structure & support','Stuff the base firmly without forcing stitches apart. Pin and test balance: support, slumping and stability depend on your fabric and stuffing, not the size table.')])
 pages.append([title('04','Head & Muzzle')]+parse(segment('### 1. Head','### 3. Body').replace('The wide cream muzzle, low-set eyes and shaggy fringe give the Highland stare.','')))
 pages.append([title('05','Body & Belly Patch')]+parse(segment('### 3. Body','### 5. Legs'))+[Diagram(),para('SCHEMATIC ONLY / Not to scale or a stitch chart.','small')])
 pages.append([title('06','Legs / Standard')]+parse(segment('### 5. Legs','#### Shortened front legs')))
 pages.append([title('07','Upright Legs, Ears & Horns')]+parse(segment('#### Shortened front legs','### 8. Tail')))
 pages.append([title('08','Tail, Fringe & Scarf')]+parse(segment('### 8. Tail','## Finishing & assembly'))+[para('TECHNIQUES / QUICK REFERENCE','h2'),para('MR: work first round into a magic ring. Spiral: do not join unless directed; move the marker. Invisible dec: work through front loops of next two stitches. BLO: use the far loop. Oval: work both sides of the chain. Lark’s head: pull folded loop under stitch, pass ends through. Ladder stitch: alternate bars on opposite sides.', 'small')])
 pages.append([title('09','Finishing & Assembly'),card('Schematic only','Pin all major parts and check clearance and balance before sewing. The head-to-neck fit and placement are untested.'),Spacer(1,6)]+parse(segment('## Finishing & assembly','## Troubleshooting')))
 pages.append([title('10','Safety, Finish & Care'),card('Critical safety','This is not a safety certification. Check eye hardware, all seams, yarn knots, scarf and removable components for the intended and foreseeable use; assess legal obligations before supply.'),Spacer(1,6)]+parse(segment('## Troubleshooting','## Colorways'))+parse(segment('## Care','## Terms of Use'))+[para('☐  Record cleaning method and recheck the dried sample.'),para('☐  Store clean and dry without crushing the fringe or components.'),para('Care test / observations: _________________________________________________')])
 pages.append([title('11','Terms & Completion')]+parse(segment('## Terms of Use',None))+[Spacer(1,8),card('Completion tracker','☐ Counts checked   ☐ Seams secured   ☐ Fit / balance tested   ☐ Ends woven in   ☐ Care test recorded'),Spacer(1,10),para('Maker: __________________________   Date: __________________________'),para('Notes / changes for next sample: _________________________________________')])
 story=[]
 for i,page in enumerate(pages):
  if i:story.append(PageBreak())
  story.extend(page)
 doc=Doc(str(P/'NS01_Hamish_Colour_Pattern_Lab.pdf'),pagesize=A4,title='NS 01 · Hamish the Highland Cow — Novality Pattern Lab',author='Novality Crochet Studio',leftMargin=M,rightMargin=M,topMargin=55,bottomMargin=53)
 doc.addPageTemplates(PageTemplate(id='main',frames=[Frame(M,53,CW,H-108,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0)],onPage=deco));doc.build(story)
if __name__=='__main__':build()
