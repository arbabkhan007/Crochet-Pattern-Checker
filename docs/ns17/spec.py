from pathlib import Path
ROOT = Path(__file__).resolve().parent
SPEC = {'code': 'NS-17',
 'title': 'Year of the Fire Goat 2027 Plushie Set',
 'subtitle': 'Fire-goat plushie with matched open 12-stitch neck seams and golden sash · seated 17 '
             'cm',
 'tagline': 'CROCHET PATTERN · US TERMS · INTERMEDIATE · 6 - 8 HOURS · INK-FRIENDLY PRINT LAYOUT',
 'md': 'docs/ns17/NS17_corrected.md',
 'hero': 'docs/ns17/assets/goat_hero.png',
 'out': 'shop/Year_of_the_Fire_Goat_2027_Plushie_Set_NS17_NovalityStore.pdf',
 'out_bw': 'shop/Year_of_the_Fire_Goat_2027_Plushie_Set_NS17_PRINT_EDITION_BW.pdf',
 'chips': ['OPEN 12-ST NECKS', 'TWO HEAD OPTIONS', 'GOLDEN SASH', 'DK #3'],
 'swatches': [('GOLDEN TAN', '#C89A5B'), ('CREAM', '#F3EBDD'), ('RED SASH', '#B33A3A')],
 'cards': [('WHAT YOU GET',
            ['Fire-goat plushie with matched open 12-stitch neck seams and golden sash',
             'Full US-terms instruction tables',
             'Finishing, troubleshooting and care pages']),
           ('VERIFICATION',
            ['✓ 5-axiom mathematical audit',
             'All round counts re-derived exactly',
             'Deterministic static analysis engine']),
           ('PRINT NOTES',
            ['US Letter, no full-bleed colour',
             'Tables sized for home printers',
             'Checklist and record pages included'])],
 'cover_note_title': 'Every proportion pinned, counted and re-derived',
 'cover_note': 'each piece is worked in the order listed and sewn in the numbered assembly '
               'sequence; all stitch counts in this edition re-derive exactly from the written '
               'rounds.',
 'component_notes': {4: '2 layers · 5 rows each',
                     9: '+ flame edging (12 peaks)',
                     10: 'prose only · 3-4 flowers + leaves'},
 'layer_counts': {4: 2},
 'extra_components': [{'title': 'Lamb set — reuses goat tables',
                       'pieces': 9,
                       'note': 'muzzle · ears · arms · legs in lamb colours'}],
 'expected_pieces': 28,
 'assembly_note': 'Sew faces and small parts first, then join pieces in the numbered assembly '
                  'order given in Finishing & assembly.',
 'main_section': '5. body — warm cream',
 'zones': (3, 4),
 'colophon': 'Assembly map, count chart, ladder equivalents and the 5-axiom table are computed '
             'from the corrected master at compile time; no sampled results.'}
