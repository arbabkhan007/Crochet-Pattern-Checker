# 07 — Construction validation report

## Evidence
- Existing simulation/geometry group: 54 passed.
- Supplied Abyssal verifier reports limb hub/socket/fin concerns; it is standalone and not the production checker.
- Production CLI run of Abyssal original outputs only two errors (ghost materials and post-stitch claim) and one short-row warning; it does not report the supplied review's Body R15 arithmetic mismatch, Body R16 contradiction, Cranial R19 unworked stitches or Fin Row4 count defect.
- Corrected Abyssal CLI output still reports piece naming, fasten-off and cinch-shut errors; these may be checker heuristics/fixture contract issues and require finding-to-source review before classifying as pattern defects.

## Classification
- Confirmed arithmetic contradictions are addressed in stitch-math report.
- Attachment topology/openings: supplied review's interpretation is not automatically proof of impossibility; original says “sc across inner edge,” so an intended seam might be possible. Exact interface needs clarification: REVIEW_REQUIRED.
- Body hub operations: stated body stitch operations leave 20 of 48 body stitches unaccounted and make 48 versus declared54; confirmed textual arithmetic contradiction, but exact physical geometry remains a separate review.
- Components, quantity, orientation/symmetry, structural support, wire routing and closure are not independently comprehensively tested by automated engine in this phase.

No claim of physical impossibility is made solely from omitted details. No construction code changed.
