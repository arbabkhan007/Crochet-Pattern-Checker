"""Build the two independent NS 15 fresh-draft PDFs. Requires ReportLab and DejaVu fonts."""
from pathlib import Path
import re, math
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Table, TableStyle, Spacer, KeepTogether, PageBreak, Flowable

HERE=Path(__file__).resolve().parent
SOURCE=HERE/'NS15_Fresh_Draft.md'
IMAGE=HERE/'cover.png'
text=SOURCE.read_text()
for name,filename in [('Sans','DejaVuSans.ttf'),('SansBold','DejaVuSans-Bold.ttf'),('Serif','DejaVuSerif.ttf'),('SerifBold','DejaVuSerif-Bold.ttf')]:
    pdfmetrics.registerFont(TTFont(name,'/usr/share/fonts/truetype/dejavu/'+filename))
registerFontFamily('Sans',normal='Sans',bold='SansBold',italic='Sans',boldItalic='SansBold')
W,H=A4; M=44; WIDTH=W-2*M; FRAME_HEIGHT=H-105

def markup(s):
    s=escape(s)
    return re.sub(r'\*\*(.*?)\*\*',r'<b>\1</b>',s)

def make_styles(bw):
    ink=colors.black if bw else colors.HexColor('#203b30')
    return {
        'body':ParagraphStyle('body',fontName='Sans',fontSize=9.3 if bw else 10,leading=13 if bw else 14.5,spaceAfter=6,textColor=colors.black),
        'note':ParagraphStyle('note',fontName='SansBold',fontSize=9,leading=13,spaceAfter=9,textColor=ink),
        'h2':ParagraphStyle('h2',fontName='SerifBold',fontSize=16,leading=20,spaceBefore=10,spaceAfter=6,textColor=ink,keepWithNext=True),
        'h3':ParagraphStyle('h3',fontName='SansBold',fontSize=11,leading=15,spaceBefore=8,spaceAfter=5,textColor=ink,keepWithNext=True),
        'cell':ParagraphStyle('cell',fontName='Sans',fontSize=8.2 if bw else 8.5,leading=11 if bw else 11.5),
        'th':ParagraphStyle('th',fontName='SansBold',fontSize=8.5,leading=11,textColor=colors.black if bw else colors.white),
    }

def make_table(rows,S,bw):
    is_steps=rows[0][0]=='Step'
    widths=([65,(WIDTH-65)/2,(WIDTH-65)/2] if is_steps else [WIDTH/3]*3)
    data=[[Paragraph(markup(cell),S['th'] if i==0 else S['cell']) for cell in row] for i,row in enumerate(rows)]
    commands=[('VALIGN',(0,0),(-1,-1),'TOP'),('GRID',(0,0),(-1,-1),0.45,colors.HexColor('#bdbdbd')),
              ('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]
    if not bw:commands += [('BACKGROUND',(0,0),(-1,0),colors.HexColor('#244c3b'))]
    # Merge identical translations so identical prose is printed once.
    if is_steps:
        commands += [('SPAN',(1,i),(2,i)) for i,row in enumerate(rows) if i and row[1]==row[2]]
    t=Table(data,colWidths=widths,repeatRows=1,splitByRow=1,hAlign='LEFT');t.setStyle(TableStyle(commands))
    if t.wrap(WIDTH,FRAME_HEIGHT)[1] > FRAME_HEIGHT-30: raise ValueError('Table too tall for a page: '+rows[0][0])
    return t

class Schematic(Flowable):
    def __init__(self,bw): super().__init__();self.width=WIDTH;self.height=194;self.bw=bw
    def draw(self):
        c=self.canv;c.setStrokeColor(colors.black if self.bw else colors.HexColor('#244c3b'));c.setFillColor(colors.black)
        c.setFont('SansBold',9);c.drawString(0,178,'Construction schematics — not to scale')
        c.setFont('SansBold',8);c.drawString(0,159,'Hanger at top of tube')
        c.ellipse(26,48,116,99);c.ellipse(46,44,61,103);c.ellipse(73,44,88,103)
        path=c.beginPath();path.moveTo(54,102);path.curveTo(44,151,97,151,80,102);c.drawPath(path);c.circle(67,102,3)
        c.setFont('Sans',7);c.drawString(108,144,'Separate closed loop');c.line(105,142,84,133)
        c.drawString(121,106,'Secure wraps at back');c.line(119,104,72,102)
        c.drawString(121,69,'Two wraps around tube');c.line(119,70,86,70)
        c.drawString(26,30,'Allow cord for knots and tails.')
        cx,cy=365,90;r=25;c.circle(cx,cy,r)
        for k in range(12):
            a=math.pi/2+k*math.pi/6;c.circle(cx+r*math.cos(a),cy+r*math.sin(a),1.1)
        for k in range(6):
            a=math.pi/2+k*math.pi/3;b=a+math.pi/3;mid=(a+b)/2
            p=c.beginPath();p.moveTo(cx+r*math.cos(a),cy+r*math.sin(a));p.curveTo(cx+51*math.cos(a),cy+51*math.sin(a),cx+51*math.cos(b),cy+51*math.sin(b),cx+r*math.cos(b),cy+r*math.sin(b));c.drawPath(p)
            radius=(.25*r+.75*51)*math.cos(math.pi/6)
            c.line(cx+radius*math.cos(mid),cy+radius*math.sin(mid),cx+57*math.cos(mid),cy+57*math.sin(mid));c.circle(cx+59*math.cos(mid),cy+59*math.sin(mid),2)
        c.setFont('SansBold',8);c.drawCentredString(cx,159,'Snowflake structure')
        c.setFont('Sans',7);c.drawCentredString(cx,19,'12 centre anchors; 6 arches and 6 points')
        c.drawCentredString(cx,8,'Schematic only — follow written rounds')

def parse_table(lines,i):
    rows=[]
    while i<len(lines) and lines[i].strip().startswith('|'):
        fields=[c.strip() for c in lines[i].strip().strip('|').split('|')]
        if not all(re.fullmatch(r'[-: ]+',f or '-') for f in fields):rows.append(fields)
        i+=1
    if any(len(row)!=3 for row in rows):raise ValueError('Expected three columns')
    return rows,i

def flowables(bw):
    S=make_styles(bw);lines=text.splitlines();out=[PageBreak()];i=0
    while i<len(lines):
        line=lines[i].strip()
        if not line or line.startswith('# '):i+=1;continue
        if line.startswith('> '):out.append(Paragraph(markup(line[2:]),S['note']));i+=1;continue
        if line.startswith('## ') or line.startswith('### '):
            sub=line.startswith('### ');heading=Paragraph(markup(line[4:] if sub else line[3:]),S['h3' if sub else 'h2'])
            if line=='## Finish and care':out.append(KeepTogether([Schematic(bw),Spacer(1,5)]))
            j=i+1
            while j<len(lines) and not lines[j].strip():j+=1
            if not sub and j<len(lines) and lines[j].startswith('### '):
                k=j+1
                while k<len(lines) and not lines[k].strip():k+=1
                if k<len(lines) and lines[k].startswith('|'):
                    rows,nxt=parse_table(lines,k)
                    subheading=Paragraph(markup(lines[j][4:]),S['h3'])
                    out.append(KeepTogether([heading,subheading,make_table(rows,S,bw),Spacer(1,6)]));i=nxt;continue
            if sub and j<len(lines) and lines[j].startswith('|'):
                rows,nxt=parse_table(lines,j);out.append(KeepTogether([heading,make_table(rows,S,bw),Spacer(1,6)]));i=nxt;continue
            if j<len(lines) and not lines[j].startswith(('#','|','- ','> ')):
                first=Paragraph(markup(lines[j].strip()),S['body'])
                out.append(KeepTogether([heading,first]));i=j+1;continue
            out.append(heading);i+=1;continue
        if line.startswith('|'):
            rows,i=parse_table(lines,i);out.append(KeepTogether([make_table(rows,S,bw),Spacer(1,6)]));continue
        if line.startswith('- '):out.append(Paragraph('&#8226; '+markup(line[2:]),S['body']));i+=1;continue
        out.append(KeepTogether([Paragraph(markup(line),S['body'])]));i+=1
    return out

class Document(BaseDocTemplate):
    def afterFlowable(self,flowable):
        if isinstance(flowable,Paragraph) and flowable.style.name in ('h2','h3'):
            self.index=getattr(self,'index',0)+1;key='topic'+str(self.index)
            self.canv.bookmarkPage(key);self.canv.addOutlineEntry(flowable.getPlainText(),key,level=0)

def cover(c,bw):
    c.saveState()
    if not bw:
        c.setFillColor(colors.HexColor('#f5f0e7'));c.rect(0,0,W,H,stroke=0,fill=1)
        c.setFillColor(colors.HexColor('#19392b'));c.rect(0,H-54,W,54,stroke=0,fill=1)
        c.setFillColor(colors.white);c.setFont('SansBold',9);c.drawString(M,H-33,'NOVALITY CROCHET STUDIO')
        c.drawImage(str(IMAGE),W/2+5,210,width=W/2-M-5,height=410,preserveAspectRatio=True,anchor='c',mask='auto')
        c.setFillColor(colors.HexColor('#19392b'));c.setFont('SansBold',9);c.drawString(M,H-170,'DESIGN CODE  NS 15')
        c.setFont('SerifBold',21);c.drawString(M,H-215,'Interchangeable')
        c.setFont('Serif',19);c.drawString(M,H-244,'Christmas Wreath')
        c.setFont('Sans',9);c.drawString(M,H-280,'A stuffed wreath with')
        c.drawString(M,H-296,'removable decorations.')
        c.setFont('SansBold',8);c.drawString(M,H-352,'US + UK  |  THREE SIZES')
        c.drawString(M,H-372,'EDITORIAL DRAFT')
        c.setFillColor(colors.HexColor('#19392b'));c.roundRect(W/2+15,216,100,20,3,fill=1,stroke=0);c.setFillColor(colors.white);c.setFont('SansBold',7);c.drawCentredString(W/2+65,222,'AI GENERATED')
        c.setFillColor(colors.black);c.setFont('Sans',7);c.drawString(M,145,'AI-generated decorative yarn illustration; not a photograph of a finished wreath.')
    else:
        c.setStrokeColor(colors.black);c.rect(M,55,W-2*M,H-110,stroke=1,fill=0)
        c.setFont('SansBold',9);c.drawString(M+20,H-90,'NOVALITY CROCHET STUDIO  |  PRINTER-SAVER')
        c.setFont('SerifBold',25);c.drawString(M+20,H-175,'Interchangeable')
        c.setFont('Serif',21);c.drawString(M+20,H-210,'Christmas Wreath')
        c.setFont('SansBold',10);c.drawString(M+20,H-260,'DESIGN CODE NS 15  |  US + UK')
        c.setFont('Sans',10);c.drawString(M+20,H-300,'Standard, large and mini — editorial draft')
        c.drawString(M+20,H-325,'White backgrounds and monochrome diagrams')
    c.setFillColor(colors.black);c.setFont('SansBold',8);c.drawString(M if not bw else M+20,105,'NOT TEST-CROCHETED — SAMPLE AND SAFETY REVIEW REQUIRED')
    c.setFont('Sans',7);c.drawString(M if not bw else M+20,90,'Gauge, yarn amounts, construction, fit and hanger are unverified.')
    c.restoreState()

def build(bw):
    path=HERE/('NS15_Fresh_Printer_Saver.pdf' if bw else 'NS15_Fresh_Colour.pdf')
    doc=Document(str(path),pagesize=A4,title='NS 15 — fresh editorial draft',author='Novality Crochet Studio')
    frame=Frame(M,49,WIDTH,FRAME_HEIGHT,leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id='body')
    def page(c,d):
        if d.page==1:cover(c,bw);return
        c.saveState();c.setFillColor(colors.black);c.setFont('SansBold',7)
        c.drawString(M,H-32,'NOVALITY CROCHET STUDIO');c.drawRightString(W-M,H-32,'NS 15  |  EDITORIAL DRAFT'+('  |  PRINTER-SAVER' if bw else ''))
        c.setStrokeColor(colors.HexColor('#bcbcbc'));c.line(M,H-40,W-M,H-40);c.line(M,39,W-M,39)
        c.setFont('Sans',6.5);c.drawString(M,27,'Not test-crocheted');c.drawRightString(W-M,27,f'NS 15 | {d.page}');c.restoreState()
    doc.addPageTemplates(PageTemplate(id='pages',frames=[frame],onPage=page))
    doc.build(flowables(bw));print('Built',path)

if __name__=='__main__':build(False);build(True)
