from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = {
    "code": "NS-03",
    "title": "Axel the Axolotl",
    "subtitle": "Soft pink axolotl with six fluffy gills, a round head and a "
                "shell-edged paddle tail · seated 11.5 cm",
    "tagline": "CROCHET PATTERN · US TERMS · ADVANCED BEGINNER · 2.5 - 3 HOURS "
               "· INK-FRIENDLY PRINT LAYOUT",
    "md": str(ROOT / "NS03_corrected.md"),
    "hero": str(ROOT / "assets" / "axel_hero.png"),
    "out": str(ROOT.parents[1] / "shop" / "Axel_the_Axolotl_NS03_NovalityStore.pdf"),
    "out_bw": str(ROOT.parents[1] / "shop"
                  / "Axel_the_Axolotl_NS03_PRINT_EDITION_BW.pdf"),
    "chips": ["52 WRITTEN ROUNDS", "12 PIECES", "6 MM EYES", "WORSTED #4"],
    "swatches": [("PALE PINK - MAIN", "#F3C9D3"),
                 ("DARK PINK - GILLS & FIN", "#C4586E")],
    "cards": [
        ("WHAT YOU GET", ["One-piece spiral head, body and tail",
                          "Arms, feet, six gills and a shell-edged fin",
                          "Finishing, troubleshooting and care pages"]),
        ("VERIFICATION", ["Independent stitch-table audit PASS",
                          "Static-analysis engine PASS",
                          "Canonical engine VERIFIED_PASS"]),
        ("PRINT NOTES", ["US Letter, ink-friendly layout",
                         "Tables sized for home printers",
                         "Bookmarks and linked contents"]),
    ],
    "cover_note_title": "One continuous spiral — no neck seam to sew",
    "cover_note": "head, neck, body and tail are worked as one piece; arms, "
                  "feet, six gills and the surface-worked fin are sewn on in "
                  "the finishing order, with the eyes locked after Rnd 9 "
                  "before stuffing.",
    "component_notes": {1: "tip closes 3 sc", 4: "8-st open edge",
                        5: "surface · 10 anchors"},
    "expected_pieces": 12,
    "expected_rounds": 52,
    "assembly_note": "Eyes and face first (after Rnd 9, before stuffing), then "
                     "gills (3 per side), arms at R17-R18 and feet at "
                     "R24-R25; fin scallops last along the R27-R36 dorsal "
                     "anchors.",
    "main_section": "1. head, body & tail",
    "zones": (),
    "colophon": "Assembly map, count chart, ladder equivalents and the "
                "verification table are computed from the corrected master "
                "at compile time; no sampled results.",
}
