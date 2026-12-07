"""Purely assumed geometric deformations; neither a constitutive nor load model."""
import json, math
from pathlib import Path
p=Path(__file__).resolve().parent
# standard nominal scenario from the modelling report
L=91.5;R=L/(2*math.pi);r=12*.45/(2*math.pi)
settings=[('reference',1.0,0.0),('hypothetical compressed seam',0.8,0.5*r),('hypothetical overfilled',1.25,0.0)]
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="460" viewBox="0 0 1200 460">','<rect width="1200" height="460" fill="#faf7f1"/>','<text x="20" y="28" font-family="sans-serif" font-size="18">Assumed seam deformation sensitivity — not a stiffness or load prediction</text>']
out=[]
for idx,(label,factor,sag) in enumerate(settings):
 cx=200+400*idx;cy=230;scale=8
 svg.append(f'<text x="{cx-160}" y="60" font-family="sans-serif" font-size="14">{label}</text>')
 # Localized deformation centred at seam angle 270 degrees. r(θ) and drop are imposed.
 polys=[[],[]]
 for j in range(241):
  t=2*math.pi*j/240; delta=math.atan2(math.sin(t-1.5*math.pi),math.cos(t-1.5*math.pi));weight=math.exp(-.5*(delta/.35)**2)
  rr=r*(1+(factor-1)*weight);drop=sag*weight
  for k,sign in enumerate([1,-1]):
   x=cx+scale*(R+sign*rr)*math.cos(t);y=cy-scale*((R+sign*rr)*math.sin(t)-drop);polys[k].append(f'{x:.2f},{y:.2f}')
 for pts in polys:svg.append('<polyline fill="none" stroke="#376e4a" stroke-width="2" points="'+' '.join(pts)+'"/>')
 svg.append(f'<text x="{cx-160}" y="385" font-family="sans-serif" font-size="12">local radius factor {factor:.2f}; imposed drop {sag:.2f} cm</text>')
 out.append({'name':label,'imposed_local_radius_factor':factor,'imposed_seam_drop_cm':sag})
svg+=['<text x="20" y="430" font-family="sans-serif" font-size="12">The deformation is an imposed illustration. No crochet stiffness, seam resistance, gravity or stuffing property was measured.</text>','</svg>']
(p/'stuffing_sensitivity.svg').write_text('\n'.join(svg));(p/'stuffing_sensitivity.json').write_text(json.dumps({'assumption':'Imposed local deformation, no physical or load model','L_cm':L,'R_cm':R,'nominal_r_cm':r,'cases':out},indent=2)+'\n')
print('Three imposed-deformation scenarios generated; not a mechanical sag prediction.')
