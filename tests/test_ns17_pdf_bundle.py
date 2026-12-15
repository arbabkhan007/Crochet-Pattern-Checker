from __future__ import annotations

import json
import re
from pathlib import Path

from PyPDF2 import PdfReader

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "NS17_US_ONLY"
MANIFEST = json.loads((OUT / "audit.json").read_text(encoding="utf-8"))
RGB = re.compile(r"([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s+([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s+([+\-]?(?:\d+(?:\.\d*)?|\.\d+))\s+(rg|RG)")


def _pdf_rgb_ops(reader: PdfReader):
    for page in reader.pages:
        stream = page.get_contents()
        if stream is None:
            continue
        content = stream.get_data().decode("latin1", "ignore")
        for match in RGB.finditer(content):
            yield tuple(float(v) for v in match.groups()[:3])


def _page_images(page) -> int:
    resources = page.get("/Resources")
    if not resources:
        return 0
    xobjects = resources.get_object().get("/XObject")
    if not xobjects:
        return 0
    return sum(1 for obj in xobjects.get_object().values()
               if obj.get_object().get("/Subtype") == "/Image")


def test_all_17_patterns_have_color_and_print_saver_pdfs_with_readable_titles() -> None:
    patterns = MANIFEST["patterns"]
    assert len(patterns) == 17
    assert len(list((OUT / "pdf" / "color").glob("*.pdf"))) == 17
    assert len(list((OUT / "pdf" / "print-saver").glob("*.pdf"))) == 17

    for item in patterns:
        code = item["code"]
        title = next(line[2:].strip() for line in (OUT / item["source_path"]).read_text(encoding="utf-8").splitlines()
                     if line.startswith("# "))
        color_path = ROOT / "NS17_US_ONLY" / "pdf" / "color" / f"{Path(item['source_path']).stem}_COLOR.pdf"
        print_path = ROOT / "NS17_US_ONLY" / "pdf" / "print-saver" / f"{Path(item['source_path']).stem}_PRINT_SAVER.pdf"
        color = PdfReader(color_path)
        printer = PdfReader(print_path)
        color_text = "\n".join(page.extract_text() or "" for page in color.pages)
        print_text = "\n".join(page.extract_text() or "" for page in printer.pages)

        assert len(color.pages) >= 2 and len(printer.pages) >= 2
        assert color.metadata.get("/Title") == title
        assert printer.metadata.get("/Title") == title
        assert title.split()[0] in color_text and title.split()[0] in print_text
        assert code in color_text and code in print_text
        assert "REVIEW REQUIRED" in color_text and "REVIEW REQUIRED" in print_text
        assert not re.search(r"\b(?:UK|British)\b", color_text, re.I)
        assert not re.search(r"\b(?:UK|British)\b", print_text, re.I)
        assert "|---|" not in color_text and "|---|" not in print_text
        assert _page_images(color.pages[0]) > 0
        assert all(_page_images(page) == 0 for page in printer.pages)

        color_ops = list(_pdf_rgb_ops(color))
        print_ops = list(_pdf_rgb_ops(printer))
        assert any(max(rgb) - min(rgb) > 1e-6 for rgb in color_ops)
        assert print_ops and all(max(rgb) - min(rgb) <= 1e-6 for rgb in print_ops)


def test_ns01_colorway_names_and_non_sample_disclaimer_are_present() -> None:
    p = OUT / "pdf" / "color" / "NS01_Hamish_the_Highland_Cow_COLOR.pdf"
    reader = PdfReader(p)
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    for name in ("Ginger", "Caramel", "Highland black", "Cream", "Roan red"):
        assert name in text
    assert "not exact yarn-shade matches" in text
    assert "Confirm rights and ownership" in text
    assert "AI-generated cover illustration" in (reader.pages[0].extract_text() or "")
    print_reader = PdfReader(OUT / "pdf" / "print-saver" / "NS01_Hamish_the_Highland_Cow_PRINT_SAVER.pdf")
    print_cover = print_reader.pages[0].extract_text() or ""
    assert "Large cover art is omitted" in print_cover
    assert "READ BEFORE STARTING" in print_cover
