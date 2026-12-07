"""Assumption-driven 2D/3D NS15 proxy models. No yarn, stitch mechanics or certification.
Run: python deliverables/ns15-verification/simulate_ns15.py
"""
import html,json,math,pathlib
from itertools import combinations
H=pathlib.Path(__file__).resolve().parent
pi=math.pi
scenario={'mini':{'range_cm':[20,24],'L':22,'N':8,'stitch_width_cm_assumed':0.35},'standard':{'range_cm':[86,97],'L':91.5,'N':12,'stitch_width_cm_assumed':0.45},'large':{'range_cm':[119,132],'L':125.5,'N':12,'stitch_width_cm_assumed':0.45}}
# front plane proxies; widths fixed from unverified draft dimension estimates.
dec=[{'name':'Poinsettia','w':8.89,'theta':0,'color':'#ba4040'}, {'name':'Snowflake','w':10.16,'theta':150,'color':'#d5e5e6'}, {'name':'Bow','w':8.89,'theta':270,'color':'#b94a47'}]

def svg_start(w,h):return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',f'<rect width="{w}" height="{h}" fill="#faf7f1"/>']
def text(a,x,y,s,size=14,color='#26372e'):a.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="sans-serif" font-size="{size}" fill="{color}">{html.escape(str(s))}</text>')
def line(a,x1,y1,x2,y2,color='#617668',w=1):a.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" stroke-width="{w}"/>')
def circle(a,x,y,r,fill,stroke='none',w=1):a.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{w}"/>')
def save(name,a): (H/name).write_text('\n'.join(a+['</svg>']))
# Symbolic chart: anchors and pathways, not official crochet symbols.
a=svg_start(1200,760);text(a,20,28,'NS 15 | 2D topology schematics — not standard stitch charts',20)
text(a,20,51,'Symbols show anchor relationships and counts only; joins, loops and physical shape require review.',13)
# flower
cx,cy=200,245;circle(a,cx,cy,18,'#e8bc42');
for i in range(6):
 t=2*pi*i/6;x=cx+82*math.cos(t);y=cy+82*math.sin(t)
 a.append(f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="63" ry="22" transform="rotate({i*60} {x:.1f} {y:.1f})" fill="#bc4949" opacity=".8"/>');circle(a,cx+21*math.cos(t),cy+21*math.sin(t),3,'#2b3029')
for t in [25,145,265]:
 t=math.radians(t);x=cx+125*math.cos(t);y=cy+125*math.sin(t);a.append(f'<ellipse cx="{x:.1f}" cy="{y:.1f}" rx="35" ry="10" transform="rotate({math.degrees(t):.1f} {x:.1f} {y:.1f})" fill="#47765b"/>')
text(a,55,395,'6 centre anchors → 6 petals; 3 leaves × 7 stitches',13)
# snowflake
cx,cy=590,245;circle(a,cx,cy,32,'none','#729399',2)
for i in range(12):
 t=2*pi*i/12;circle(a,cx+32*math.cos(t),cy+32*math.sin(t),3,'#385e68')
for i in range(6):
 t=2*pi*i/6; x=cx+120*math.cos(t);y=cy+120*math.sin(t);line(a,cx+32*math.cos(t),cy+32*math.sin(t),x,y,'#729399',4)
 for sign in [-1,1]:
  t2=t+sign*pi/5;line(a,cx+85*math.cos(t),cy+85*math.sin(t),cx+85*math.cos(t)+25*math.cos(t2),cy+85*math.sin(t)+25*math.sin(t2),'#729399',3)
text(a,435,395,'12 R1 anchors → 6 arches → 6 arms',13)
# bow
cx,cy=980,245
for dx in [-60,60]:a.append(f'<ellipse cx="{cx+dx}" cy="{cy}" rx="60" ry="38" fill="#ba4b4b" opacity=".75"/>')
for dx in [-27,27]:a.append(f'<path d="M{cx+dx} {cy+20} l{dx} 125 l30 -15 l{-dx//2} -110 Z" fill="#a73e3e"/>')
a.append(f'<rect x="{cx-17}" y="{cy-34}" width="34" height="68" fill="#e2b264"/>')
text(a,830,395,'2 loops × ch24; 2 tails × 14; band 4 × 5',13)
# tube grid
text(a,30,455,'Unwrapped tube: spiral order and aligned seam pairs (schematic, not actual loop topology)',16)
for row,(n,label) in enumerate([(12,'Standard / large: 12 pairs'),(8,'Mini: 8 pairs')]):
 y=500+row*115;text(a,30,y-12,label,14)
 for j in range(3):
  for i in range(n):
   x=280+i*50;yy=y+j*23;circle(a,x,yy,5,'#56856b');
   if i:line(a,x-45,yy,x-5,yy,'#94aa98')
 for i in range(n):line(a,280+i*50,y-6,280+i*50,y+52,'#d8b85f',1)
 text(a,915,y+22,f'{n} matched pairs',13)
text(a,30,742,'The longitudinal lines indicate hypothetical matched indices; twisted orientation and seam security require physical checks.',12)
save('01_topology_2d.svg',a)
# metric and three projected schematic models
metrics={};all_objs=[]
a=svg_start(1200,1050);text(a,20,28,'Scale scenarios: estimated motifs on midpoint wreaths',20)
text(a,20,51,'Centimetres, exact-to-assumption scale within each panel; square boxes are proxies, not motif outlines.',13)

def projection(v,mode):
 x,y,z=v
 if mode=='front':return x,-y
 if mode=='rear':return -x,-y
 # 3/4 orthographic: tilt and yaw, not perspective
 ya=.62; xa=.8;xx=x*math.cos(ya)+z*math.sin(ya);zz=-x*math.sin(ya)+z*math.cos(ya)
 return xx,-(y*math.cos(xa)-zz*math.sin(xa))

def model(name,d):
 L=d['L'];R=L/(2*pi);r=d['N']*d['stitch_width_cm_assumed']/(2*pi)
 assert R>r
 verts=[];faces=[];nu,nv=80,16
 for u in range(nu):
  th=2*pi*u/nu
  for v in range(nv):
   ph=2*pi*v/nv; verts.append(((R+r*math.cos(ph))*math.cos(th),(R+r*math.cos(ph))*math.sin(th),r*math.sin(ph)))
 for u in range(nu):
  for v in range(nv):
   a=u*nv+v;b=((u+1)%nu)*nv+v;c=((u+1)%nu)*nv+(v+1)%nv;d2=u*nv+(v+1)%nv;faces.append([a,b,c,d2])
 panels=[];boxes=[]
 for item in dec:
  t=math.radians(item['theta']); x=R*math.cos(t);y=R*math.sin(t);w=item['w'];z=r+.18
  coords=[(x-w/2,y-w/2,z),(x+w/2,y-w/2,z),(x+w/2,y+w/2,z),(x-w/2,y+w/2,z)]
  panels.append((item,coords));boxes.append({'name':item['name'],'xmin':x-w/2,'xmax':x+w/2,'ymin':y-w/2,'ymax':y+w/2})
 tiepaths=[]
 # Last path is a hypothetical seam at 180°; its actual angular position is unspecified.
 for theta in [0,150,270,88,92,180]:
  t=math.radians(theta);tiepaths.append([((R+(r+.14)*math.cos(p))*math.cos(t),(R+(r+.14)*math.cos(p))*math.sin(t),(r+.14)*math.sin(p)) for p in [2*pi*i/48 for i in range(49)]])
 # OBJ geometries are simplified panels and individual tie wraps; no loops/knots or fixation physics.
 obj=['# NS15 schematic proxy, cm; not a measured crochet sample',f'# r assumes width={d["stitch_width_cm_assumed"]} cm per stitch', 'o wreath_torus']
 for v in verts:obj.append('v %.6f %.6f %.6f'%v)
 for f in faces:obj.append('f '+' '.join(str(x+1) for x in f))
 off=len(verts)
 for item,coords in panels:
  obj.append('o '+item['name'].lower()+'_box_proxy')
  for v in coords:obj.append('v %.6f %.6f %.6f'%v)
  obj.append('f '+' '.join(str(off+k) for k in (1,2,3,4)));off+=4
 for idx,path in enumerate(tiepaths):
  label='decoration_tie' if idx<3 else ('hanging_wrap' if idx<5 else 'hypothetical_seam')
  obj.append(f'o {label}_{idx+1}')
  for v in path:obj.append('v %.6f %.6f %.6f'%v)
  obj.append('l '+' '.join(str(off+k+1) for k in range(len(path))));off+=len(path)
 (H/(name+'_assembly_proxy.obj')).write_text('\n'.join(obj)+'\n')
 # 2D boxes overlap test, conservative as real motifs do not occupy full square.
 overlap=[]
 for p,q in combinations(boxes,2):
  dx=max(0,min(p['xmax'],q['xmax'])-max(p['xmin'],q['xmin']));dy=max(0,min(p['ymax'],q['ymax'])-max(p['ymin'],q['ymin']))
  overlap.append({'a':p['name'],'b':q['name'],'box_overlap':dx>0 and dy>0,'overlap_width_cm':dx,'overlap_height_cm':dy})
 hanger={'xmin':-.5,'xmax':.5,'ymin':R-.5,'ymax':R+.5}
 hanger_tests=[]
 for p in boxes:
  dx=max(0,min(p['xmax'],hanger['xmax'])-max(p['xmin'],hanger['xmin']));dy=max(0,min(p['ymax'],hanger['ymax'])-max(p['ymin'],hanger['ymin']));hanger_tests.append({'motif':p['name'],'box_overlaps_1cm_hanger_zone':dx>0 and dy>0})
 # Maximum radial reach of a square corner beyond outer ring; not material interference.
 overhang={p['name']:max(0,max(math.hypot(x,y) for x in [p['xmin'],p['xmax']] for y in [p['ymin'],p['ymax']])-(R+r)) for p in boxes}
 # One linear-elastic ideal cylinder: engineering strain estimate only, no material modulus/real prediction.
 # Ideal uniform solid circular beam, constant curvature; hypothetical E only.
 # E in N/cm², I in cm⁴, moment in N·cm, energy in N·cm. Not a stuffed crochet model.
 I=pi*r**4/4
 stiffness=[{'label':label,'E_N_per_cm2_assumed':E,'bending_moment_N_cm':E*I/R,'total_bending_energy_N_cm':E*I*L/(2*R**2)} for label,E in [('soft',0.1),('medium',0.5),('stiff',2.0)]]
 return {'L_cm':L,'N':d['N'],'stitch_width_cm_assumed':d['stitch_width_cm_assumed'],'tube_r_cm_assumed':r,'centreline_radius_cm':R,'centreline_diameter_cm':2*R,'outer_diameter_cm_estimate':2*(R+r),'ideal_bend_surface_strain_r_over_R':r/R,'solid_beam_proxy_only':stiffness,'box_collisions':overlap,'hanger_zone_checks':hanger_tests,'proxy_box_radial_overhang_cm':overhang,'source_target_range_cm':d['range_cm']},(verts,faces,panels,tiepaths,boxes)

for idx,(name,d) in enumerate(scenario.items()):
 m,geom=model(name,d);metrics[name]=m
 verts,faces,panels,paths,boxes=geom
 # 2D output all boxes and ring to same scale per panel.
 cx=180+idx*400;cy=270;R=m['centreline_radius_cm'];r=m['tube_r_cm_assumed'];extent=R+r+8;sc=160/extent
 circle(a,cx,cy,(R+r)*sc,'#dcece1','#427455',2);circle(a,cx,cy,max(0,R-r)*sc,'#faf7f1','#427455',2)
 for p,item in zip(boxes,dec):
  x=cx+p['xmin']*sc;y=cy-p['ymax']*sc;w=(p['xmax']-p['xmin'])*sc
  a.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{w:.2f}" fill="{item["color"]}" fill-opacity=".32" stroke="{item["color"]}"/>')
 text(a,cx-155,95,f'{name.title()}  L={m["L_cm"]:.1f} cm',17)
 text(a,cx-155,445,f'D centre {m["centreline_diameter_cm"]:.2f} cm; r {r:.2f} cm*',13)
 text(a,cx-155,465,f'D outer {m["outer_diameter_cm_estimate"]:.2f} cm*',13)
 # multi-angle model: project mesh in depth-sorted painter method; displayed as schematic.
 b=svg_start(1200,470);text(b,18,28,name.title()+' — schematic multi-angle geometry, cm-based assumptions',19)
 for vi,mode in enumerate(['front','angled','rear']):
  x0=200+vi*400;y0=245;sc2=150/extent
  # torus as wireframe avoids hidden-surface / occlusion claims.
  for u in range(0,80,2):
   points=[projection(verts[u*16+v],mode) for v in range(16)]+[projection(verts[u*16],mode)]
   b.append('<polyline fill="none" stroke="#6c927b" stroke-width=".7" points="'+' '.join(f'{x0+x*sc2:.1f},{y0+y*sc2:.1f}' for x,y in points)+'"/>')
  for v in [0,4,8,12]:
   pts=[projection(verts[u*16+v],mode) for u in range(80)]+[projection(verts[v],mode)]
   b.append('<polyline fill="none" stroke="#356b48" stroke-width="1" points="'+' '.join(f'{x0+x*sc2:.1f},{y0+y*sc2:.1f}' for x,y in pts)+'"/>')
  for item,coords in panels:
   pts=[projection(v,mode) for v in coords]
   b.append(f'<polygon fill="{item["color"]}" fill-opacity=".28" stroke="{item["color"]}" points="'+' '.join(f'{x0+x*sc2:.1f},{y0+y*sc2:.1f}' for x,y in pts)+'"/>')
  for path_index,path in enumerate(paths):
   pts=[projection(v,mode) for v in path];color='#ae3971' if path_index==5 else '#bd8d3c';b.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.5" points="'+' '.join(f'{x0+x*sc2:.1f},{y0+y*sc2:.1f}' for x,y in pts)+'"/>')
  text(b,x0-145,65,mode.upper()+(' (panels shown through mesh)' if mode=='rear' else ''),14)
 text(b,20,450,'Gold: idealized wraps; pink: hypothetical seam at 180°. No seam, knot, retention or fabric physics is modeled.',12)
 save(name+'_views_3d.svg',b)
text(a,25,550,'* Tube radius assumes 0.35 cm per mini stitch or 0.45 cm per worsted stitch, not measured gauge.',14)
text(a,25,578,'Decoration squares represent maximum bounding boxes; overlap is conservative and not proof of physical collision.',14)
text(a,25,606,'Different panels use different scales. Shaded motifs are not instructions, stitch charts, or measured samples.',14)
text(a,25,660,'Formula: D centre = L / π; D outer ≈ L / π + 2r. Diameter is not the size of the inner opening.',15)
text(a,25,690,'Fixed placement scenario: poinsettia 0°, snowflake 150°, bow 270°, hanger 90°. Other placements not checked.',14)
save('02_scale_2d.svg',a)
(H/'simulation_metrics.json').write_text(json.dumps({'method':'Midpoint lengths, hypothetical constant stitch widths, equal-angle/flat square proxy models. Bounding-box intersection in xy plane, not mesh interference or physical collision.','motifs_cm':dec,'scenarios':metrics},indent=2)+'\n')
for name,m in metrics.items():print(name,'D',round(m['centreline_diameter_cm'],2),'r',round(m['tube_r_cm_assumed'],2),'outer',round(m['outer_diameter_cm_estimate'],2),'collisions',[(x['a'],x['b']) for x in m['box_collisions'] if x['box_overlap']], 'hanger', [x['motif'] for x in m['hanger_zone_checks'] if x['box_overlaps_1cm_hanger_zone']])
