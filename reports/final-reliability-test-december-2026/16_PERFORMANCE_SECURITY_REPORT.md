# 16 — Performance and security report

No destructive load/fuzz tests were run. Snapshot was safely created before tests; all probes used read-only repository inputs or in-memory strings. No secrets were printed; environment scan reported only presence/absence, and provider credential names were absent.

A bounded parser smoke probe under a 10-second timeout parsed an instruction with repeat multiplier 1,000,000 in about 8 seconds and returned a three-million produced count without expansion. This is not an exhaustion test; it shows very large counts are accepted and can reach scoring/state propagation. No maximum repeat bound/overflow policy was verified. Do not use larger sizes until a dedicated resource-limited worker/test is designed.

Not tested: deep nesting, PDF bombs, path traversal, malicious formats, memory caps, interrupted validation, live provider timeout/API failures, or log redaction with a dummy secret. Regular suite runtime ~16.3 seconds is not a performance benchmark. No unexplained crash/false pass result beyond parser probes described elsewhere is assessed as a security exploit. Recommended next step: bounded fuzz harness in isolated subprocess with CPU/memory limits and temp-only paths.
