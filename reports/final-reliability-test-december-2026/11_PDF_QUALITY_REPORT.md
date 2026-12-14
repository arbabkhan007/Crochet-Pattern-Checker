# 11 — PDF quality report

Automated PDF test group: 25 passed, 7 failed. Failures are detailed in `02_COMPLETE_REGRESSION_REPORT.md`. Main causes: strict eye-placement regex in `tools/ns01_pdf_model.py` cannot extract equivalent current Hamish wording; cover image fixture absent. This prevents the dependent generation tests from reaching full output assertions.

No visual page rendering or human page inspection was performed. No synthetic corpus covered fonts, page dimensions, margins, pagination, readability, links, metadata, empty/corrupt pages, images/resolution, monochrome edition, or output text extraction. Pattern correctness/PDF quality score separation was not independently exercised end-to-end.

Current PDF release status: blocked/not demonstrated. The source phrase should not be changed solely to satisfy an implementation regex; parse a structured field or accept equivalent author wording. No PDF code was modified.
