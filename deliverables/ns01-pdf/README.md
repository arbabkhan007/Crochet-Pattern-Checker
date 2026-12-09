# NS 01 — Hamish PDF

The PDF uses the current NS-01 editorial text from the collection batch, with a new AI-generated cover illustration (not a photograph of a sample). It is an editorial working draft, not test-crocheted or certified. Placement, finished size and construction require a made sample; quantities are estimates.

Build with `python build.py` with ReportLab installed and DejaVu fonts at `/usr/share/fonts/truetype/dejavu/`. The script reads the first pattern from the collection batch. PDF accessibility tagging has not been established.

`NS01_Hamish_Pattern_Lab.pdf` is the 12-page Pattern Lab edition, built with `build_lab.py`. Its checkboxes and writing lines are printable only; they are not interactive PDF form fields. The cover image is AI-generated, and diagrams are schematic. The page layout, source construction table extraction, and page numbering were checked; these checks do not verify physical construction or safety.

`NS01_Hamish_Colour_Pattern_Lab.pdf` is the colour edition styled after the user-supplied NS-01 sample: warm cream, dark green, ginger accents and an illustrated cover. It retains the newer collection draft rather than adopting older reference instructions. Build with `build_lab_colour.py`; checkboxes are print-only.

`NS01_Hamish_Colour_Editorial.pdf` removes the Pattern Lab branding and Pattern Check page. Build via `build_colour_revision.py`. `check_colour_revision.py` checks only head and body round arithmetic. PDF extraction, pagination and text bounds were checked separately; these are not an AXIOM certification, a complete machine verification, physical test or determination of Etsy readiness. The draft and safety cautions remain because sample testing is outstanding.
