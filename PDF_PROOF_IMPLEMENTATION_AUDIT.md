# Implementation audit — working record

This audit is **in progress**, not the final repository-wide verdict.
Audit starting baseline: main `2e4ce51be86541a5087692ce1b07891cea54b3cc`.
Dependency update: PR #53 is now merged as main `65fad9e`; its runtime and CI
changes are incorporated through a merge into the open Phase 1 branch.
PR #54 is prepared for review and is not claimed merged.

## Current Phase 3 checkpoint

Current fetched main is `4b3e9cb` (merged PR #54). The earlier branch narrative
below is historical. PR #55 contains independently verified Phase 2 work and
remains open for review. This separate Phase 3 branch adds selected-field v2;
see [capabilities, measured results and exclusions](docs/phase-three-content-coverage.md).
The broader roadmap and human acceptance gates remain incomplete; no overall
completion percentage is inferred from these regression results.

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
   object provenance are explicitly unrecorded. Selected-field traversal now records bounded verified object references and
   family-level applicability; unsupported/direct-object locations remain
   explicitly unrecorded.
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

## Integrated verification update

The configured local suite passed **309 tests with zero skips** after integrating
PR #53. Real veraPDF pass/fail and RowSpan controls, real English/Hindi OCR and
web OCR executed using the existing pinned validator and local best models.
This is test execution evidence, not an OCR accuracy or universal PDF safety
percentage. Cross-platform results for the new branch remain subject to CI.

Additional regression coverage separates each extractor's page evidence, copies
only numeric reading-order references, preserves null timings on worker failure,
and keeps incomplete profiles incomplete despite confirmed blocking findings.

Standard privacy now derives selected-field completion from observed bounded
traversal, source counts and error outcomes. Supported clean/leaking native PDFs
produce 0/1 respectively; malformed XMP and mixed image/text remain 2 with leaks
retained. The installed CLI passed all 18 legacy/native-profile/standard-profile
cases, including invalid inputs and mixed batches. The focused real-validator
and profile run passed 26 tests. Broader representations and the remaining
phase backlog are not declared complete.

Final integrated verification: 309 passed, zero skipped in 61.34 seconds with
real validator and OCR paths configured. The rebuilt wheel passed the fresh
environment smoke test, exact legacy JSON/HTML reference comparison, source
parity checks and browser upload flow. All seven profiles have installed-command
coverage; the tagged baseline is explicitly synthetic test approval. The full repository audit and broader PDF representation support remain open.

## Draft completion

The two declared draft blockers are closed for the selected-field contract:
verified indirect container references (bounded at 256) and observed family-level
applicability/absence, exposed in JSON and expandable offline HTML evidence.
Regression fixtures cover empty families, real annotation references, malformed
XML, report truncation without inspection truncation and unchanged inputs.
This completes the PR's coverage architecture scope, not the remaining roadmap.

Draft-completion verification: **314 passed, zero skipped in 68.89 seconds**
with real veraPDF and English/Hindi OCR configured. Fresh-wheel source parity,
legacy JSON/HTML references and browser upload smoke checks passed. The preceding
87f682a revision passed all nine CI jobs; the completed head receives its own
CI run before review readiness is finalized.
