# Phase 4 checkpoint — grouped opaque-path observations

This checkpoint originally started independently from main `4b3e9cb`.
It has been integrated with Phase 2 (PR #55) and Phase 3 (PR #56) after
both their main integration suites passed. The current integration base is
`32f9b036891ae68bb88939fc971974627ff7db0d`.

## Fixed failure

Two identical opaque rectangles covering recoverable text defeated the previous
single-path comparison: disabling either rectangle left the other hiding the
reference glyph pixels. The renderer now compares the candidate paths together
in four states (original, paths disabled, paths and preceding text disabled,
preceding text disabled). It restores every changed in-memory object even when
rendering fails. Original files are never saved.

Multiple contributing candidates produce review rule `PRIV-OVERLAY-003`, with
shape count, candidate bounds and measured suppressed/reference pixel counts.
Single-path rule IDs remain unchanged. Confirmed term rule `PRIV-TERM-001` stays
separate. HTML gives the new review rule a readable title.

This is region-based evidence: preceding text objects overlapping the matched
region are compared. It is not exact character-to-object attribution. Paths
preceding the first selected path delimit the text used in a group. If text is
interleaved between paths, the comparison does not establish its contribution.
Candidate bounds do not prove that every path contributes or every character is
hidden. No claim of irreversible removal is made.

## Bounds and limitations

The existing 10,000-object/eight-level traversal guards remain. At most 64 paths
per matched region and 20 render comparisons per page are allowed. An exceeded
limit raises an explicit failure; it does not silently certify the page. Each
render retains the existing maximum dimension of 1,200 pixels. Candidate
collection stores text positions rather than copying the preceding object list
for every path.

Only opaque filled paths are assessed. Transparent shapes, image overlays,
arbitrary interleaved paint orders and exact glyph attribution remain outside
this supported extension. Existing clipping, blend, nested transformation and
rotation controls are retained. Render-based evidence is never a substitute for
native term matching, accessibility checks or human review.

## Controlled results

The labelled grouped-paint grid contains 16 cases: stacked rectangles, partially
overlapping rectangles covering the complete region, non-overlapping rectangles
and clipped-away rectangles, each at 0/90/180/270 degrees. Eight expected visual
observations and eight negative controls matched. Suppression is 100% for the
eight positive controls; that percentage describes their rendered reference
pixels, not document safety or real-world recall. All cases preserve the input
hash and original rendered pixels after inspection.

Additional controls exercise shapes before text, the 65-path limit, and failure
restoration. An installed-command test verifies the separate confirmed match and
review observation, exit 1 in the supported standard-privacy scope, agreement
with HTML and masking in JSON, HTML and diagnostics. The transparent single-path
negative control remains in the existing suite.

These are development regression fixtures, not an independent holdout. Public
unlabelled corpora are not included in supervised accuracy calculations. Phase 4
remains partial for the unsupported representations listed above.

## Verification history

The initial full run recorded 329 passes and two failures: legacy exact and
normalized overlay tests require the existing “Review whether” remediation
wording. The implementation restored that wording; neither assertion was
removed or relaxed. The affected set then passed all 43 tests. A fresh-wheel
full rerun follows this correction. Poppler rendering of the stacked-rectangle
control was visually inspected: the term is obscured while native extraction
still recovers it.

Final configured Linux suite: **334 passed, zero skips, 93.35 seconds**.
The 43-test affected set passed. Real local veraPDF 1.30.4 and English/Hindi
Tesseract best-model integrations were enabled. This branch has fewer tests
than the Phase 3 branch because it starts independently from main and does not
copy the unmerged Phase 3 tests. Cross-platform CI is separate.

## Integrated validation (24 December 2026)

The integrated runtime source and fixtures passed 411 local tests, with five
optional validator/OCR cases skipped in the available environment. A fresh-wheel
installation and privacy/accessibility CLI and web smoke also passed. These
results cover the combined Phase 2–4 source, not customer accuracy. The two
documentation updates record the verified Phase 3 merge; hosted CI for this
integrated PR remains pending.
