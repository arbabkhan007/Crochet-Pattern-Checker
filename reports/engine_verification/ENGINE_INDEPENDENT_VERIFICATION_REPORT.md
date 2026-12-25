# Independent Reference Verification Report

Verdict: **MACHINE_VERIFICATION_INCOMPLETE**

The independent reference verifier (`reference.py`) re-implements stitch arithmetic from first principles and does NOT call the canonical engine or share its registry.

## Bucket accounting (no silent skips — every fixture is accounted for)

- corpus fixtures: 42
- fully compared (both executed, complete normalized comparison): 39
- matching: 39
- divergent: 0
- unsupported (both UNSUPPORTED, rule 4 exclusion — never agreement): 1
- unexecuted (both rejected with identical classification — never a verified match): 2
- reference errors: 0
- engine crashes: 0
- execution coverage: 92.86% of corpus
- invariant: 42 = matching + divergent + unsupported + unexecuted + ref_errors + engine_crashes

## Every recorded disagreement / exclusion (with reason)

- [both-unsupported] fx_16_unsupported: both engines UNSUPPORTED — coverage recorded, excluded from agreement (rule 4)
- [both-reject-agree] fx_63_malformed_bracket: both EXECUTION_ERROR with matching error classification/locations — no execution to compare (not a verified match)
- [both-reject-agree] fx_64_malformed_token: both EXECUTION_ERROR with matching error classification/locations — no execution to compare (not a verified match)

## Check-level failures (must be empty for PASS)

- (none)
