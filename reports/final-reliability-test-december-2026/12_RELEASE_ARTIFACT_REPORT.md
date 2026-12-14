# 12 — Release artifact report

Two release/archive tests fail because expected checked-in/generated artifacts are absent:
- Release collection test seeks at least one `release/NS01_*_Crochet_Pattern.pdf` and raises `StopIteration` immediately.
- NS16/NS17 archive test expects `release/Novality_Crochet_Studio_NS16-NS17_PDF_AND_MARKDOWN_COLLECTION.zip`, which does not exist.

No build was run to generate release artifacts, because the canonical cover asset is also missing and this audit avoids adding generated binaries to user work. No byte identity, CRC, archive membership, print/color edition or final release readiness is established. These are release-input/configuration blockers, not evidence that generated PDFs would necessarily be corrupt. Required: restore authorized source assets/build inputs, run builders to temporary output, inspect artifacts and then verify archived byte identity.
