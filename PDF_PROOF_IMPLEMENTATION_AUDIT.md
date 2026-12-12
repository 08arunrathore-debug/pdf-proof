# Implementation audit — working record

This audit is **in progress**, not the final repository-wide verdict.
Baseline: current main `2e4ce51be86541a5087692ce1b07891cea54b3cc`.
Open implementation dependency: PR #53, head
`2af2d74091169ef76ac286931969283cef768620`; reviewed separately from main.
Its green CI does not imply its implementation is already on main.

## Confirmed findings

1. The legacy release policy considered only `partial` and `failed` incomplete.
   Unknown/unsupported module states could therefore pass. It also trusted a
   module's completed status despite contradictory failed-stage evidence.
   Fixed on the Phase 1 feature branch, with focused regression tests.
2. Profile requirements were implicit across CLI/engine branches. An explicit
   seven-profile contract now derives completion from mandatory observed stage
   results. Required missing observations cannot pass.
3. Legacy stage results do not contain individual durations or complete page/
   object evidence. Executed stages now have measured timing; unavailable stage timings and
   object provenance are explicitly unrecorded. Complete provenance
   instrumentation is still required, not silently assumed complete.
4. Full inspection remains partial across several content/discovery/overlay/
   OCR/reading-order paths. Introducing profiles does not promote those stages.
5. Real veraPDF rule-output preservation and source-reviewed expectation
   agreement are different measures. The historical 296/297 reviewed result
   retains an unresolved upstream RowSpan case; no parser remapping is justified
   merely to reach a perfect score.
6. Prior corpus execution counts include duplicate/variant documents. Processing
   success is not precision, recall or a document-safety percentage.
7. Customer interviews, real pilot exports and human assistive-technology
   acceptance have no completed evidence and remain human-dependent.

## Requirement classifications

Final F01–F10 and sub-component classifications are pending completion of the
mandatory full review and integrated dependency validation. No historical
80%/56.25% figure is adopted as a current score. Final scoring will use
Complete=1, Partial=0.5, Missing/Unverified=0 with explicit separate technical
and broader-roadmap denominators.

See [coverage contracts](PDF_PROOF_COVERAGE_MATRIX.md) and
[ordered backlog](PDF_PROOF_REMAINING_BACKLOG.md). Existing historical validation
records remain evidence for their stated revision, not automatic validation of
this branch.
