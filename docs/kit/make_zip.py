"""Pack all 17 Novality patterns into one distributable zip (run from repo root).

Before packing, each design's colour and printer-saver PDFs must pass a
parity check: the same page count and identical extracted text (apart
from the gold/grey chart-bar wording).  Both editions are built by the
shared builder from one spec + master, so any text drift means one
file is stale or came from a different source — packing refuses.
"""
import pathlib
import zipfile

ROOT = pathlib.Path(".")
NUMS = ["01", "02", "03", "04", "05", "06", "07", "08", "09",
        "10", "11", "12", "13", "14", "15", "16", "17"]
ZIP_NAME = "NovalityStore_All_17_Patterns.zip"


def _normalised_page_texts(path):
    try:
        import pymupdf
    except ImportError as exc:
        raise SystemExit(
            "pymupdf is required for the colour/BW parity check") from exc
    doc = pymupdf.open(str(path))
    pages = []
    for i in range(doc.page_count):
        text = " ".join(doc[i].get_text().split())
        text = text.replace("Gold bars = marked zones",
                            "Bars = marked zones")
        text = text.replace("Grey bars = marked zones",
                            "Bars = marked zones")
        pages.append(text)
    return pages


def assert_pair_parity(colour_path, bw_path):
    """Refuse (SystemExit) when a colour/BW pair has drifted apart."""
    colour = _normalised_page_texts(colour_path)
    bw = _normalised_page_texts(bw_path)
    if len(colour) != len(bw):
        raise SystemExit(
            f"colour/BW page counts differ for {colour_path}: "
            f"{len(colour)} vs {len(bw)}")
    for i, (a, b) in enumerate(zip(colour, bw, strict=True)):
        if a != b:
            pos = next((j for j, (x, y) in enumerate(zip(a, b, strict=True)) if x != y),
                       min(len(a), len(b)))
            raise SystemExit(
                f"colour/BW text differs for {colour_path} on page "
                f"{i + 1} near ...{a[max(0, pos - 40):pos + 40]!r} "
                f"...vs... {b[max(0, pos - 40):pos + 40]!r}")
    return True


def main():
    out = ROOT / ZIP_NAME
    if out.exists():
        out.unlink()
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in NUMS:
            d = ROOT / f"docs/ns{n}"
            md = d / f"NS{n}_corrected.md"
            rep = d / f"NS{n}_validation_report.md"
            spec = d / "spec.py"
            files = [md, rep]
            ns = {"__file__": str(spec)}
            exec(compile(spec.read_text(), str(spec), "exec"), ns)
            S = ns["SPEC"]
            files += [ROOT / S["out"], ROOT / S["out_bw"]]
            for f in files:
                if not f.exists():
                    raise SystemExit(f"missing {f}")
            assert_pair_parity(ROOT / S["out"], ROOT / S["out_bw"])
            for f in files:
                z.write(f, f"NS-{n}/{f.name}")
                count += 1
        z.write(ROOT / "docs/kit/audit_lib.py", "VERIFICATION/audit_lib.py")
        z.write(ROOT / "docs/kit/audit_overrides.py", "VERIFICATION/audit_overrides.py")
        z.write(ROOT / "docs/kit/build_store_pdf.py", "VERIFICATION/build_store_pdf.py")
        z.write(ROOT / "docs/kit/build_pattern_pdf.py", "VERIFICATION/build_pattern_pdf.py")
        count += 4
    print("zip written:", out, out.stat().st_size, "bytes,", count, "files")


if __name__ == "__main__":
    main()
