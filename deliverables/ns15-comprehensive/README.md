# NS 15 editorial revision — deliverables

Start with `NS15_Clean_Full_Colour.pdf` or `NS15_Clean_Printer_Saver.pdf`; their matching source is `NS15_Clean_Editorial_Draft.md`. The cover illustration is AI-generated, with a diagrammatic six-petal motif overlaid. It is not a photo or a stitch-accurate sample.

Read `AXIOM_LEDGER.md` for A1–A6 scope, results and remaining issues. `SIMULATION_SUMMARY.md` explains the 2D SVGs, 3D OBJ proxies, assumed dimensions, box-overlap checks and the illustrative (not predictive) stuffing sensitivity. SVGs open in a browser; OBJ models can be rotated in a 3D viewer. The pattern remains an untested editorial draft and is not safety certified.

Reproduction (Python 3, reportlab, pypdf, Pillow and DejaVu fonts required):

1. `python deliverables/ns15-comprehensive/prepare_pattern.py`
2. `python deliverables/ns15-comprehensive/compose_cover_art.py`
3. `python deliverables/ns15-comprehensive/build_pdf.py`
4. `python deliverables/ns15-comprehensive/verify_ns15.py`
5. `python deliverables/ns15-comprehensive/simulate_ns15.py`
6. `python deliverables/ns15-comprehensive/stuffing_sensitivity.py`

The generated `formal_results.json` fingerprints the Markdown and colour PDF. The program checks specific model transitions and instruction pairs, not complete natural-language or physical correctness.
