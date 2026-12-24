# Phase 8 checkpoint — script-free offline finding filters

Reports now expose finding filters for document, severity, page, rule, source,
result type and the finding module's coverage state. Native radio groups and
CSS `:has()` selectors preserve the existing **no script/no external asset**
report contract. There are no network calls, event handlers or executable values.
Evidence appears as escaped HTML labels; only generated numeric tokens enter
CSS selectors. Existing hostile-evidence escaping tests remain unchanged.

All seven fields combine as an intersection. Reset restores all records.
Document coverage, exact stage denominators, finding totals and the release
policy remain visible and unchanged even when no findings match the display
filters. Filtering is a display operation, never a way to pass an incomplete
check. Printing uses the active filtered view; the controls warn about this.
A visible print-only warning also identifies an active filtered copy when the
controls themselves are hidden in print. The existing hosted Chromium workflow
includes print-media, intersection, reset and unchanged-policy checks at both
viewports.
Machine-readable JSON remains the full unfiltered result with the same schema.

Each field exposes at most 256 distinct filter values, with an explicit notice
when more exist. All records remain present and visible under All. The cap
bounds extra CSS/control size but does not truncate findings. A browser without
CSS `:has()` continues to display all findings; the dependency is stated in the
report. Large reports with more than 256 values cannot individually select every
value through this control. No inaccessible CSS-generated live count is claimed.

## Verification

Existing report policy/escaping checks passed without removing the script-free
assertion. New tests verify seven labelled native groups, numeric selector
isolation from malicious values, unchanged JSON/outcomes, native reset, and
300-record retention while capping a 300-value source filter.

Keyboard browser automation in the embedded Chromium host verified:

| Viewport | Source filter | Combined source/severity | Reset | Horizontal overflow | Release policy |
| --- | ---: | ---: | ---: | --- | --- |
| 1,200 × 900 | 1 visible record | 0 | 2 | No | Incomplete, unchanged |
| 390 × 844 | 1 visible record | 0 | 2 | No | Incomplete, unchanged |

The control report is authored UI test data, not an actual customer inspection.
Summaries were focused and opened with Space; radios were focused and selected
with Space; reset was activated with Enter. Automated pointer clicks timed out
waiting for a stable summary element in this embedded host, including after
bringing the page forward. No forced clicks were substituted, and pointer
verification is not claimed. A complete automated upload-to-rerun flow and human
screen-reader review remain Phase 9/human tasks.

The published native-text HTML example was regenerated from the unchanged JSON
reference. Its stylesheet includes the new controls; the clean example has no
finding filter panel. The installed-wheel parity check must still match the
published HTML and JSON exactly. No schema migration, gate change, inspection
coverage promotion or input PDF modification is involved.

Remaining reporting work includes broader remediation/provenance presentation,
complete seven-profile CI examples and verification of later phase data after
integration. This checkpoint does not declare the whole reporting roadmap done.

Original independent checkpoint Linux full suite: **316 passed, zero skips, 57.65 seconds**.
The subsequently added 300-value cap control also passed in the final seven-test
report/filters set. No runtime code changed after that full run. Real validator
and English/Hindi OCR were configured. Fresh-wheel source parity, exact published
reference matching and installed CLI/web upload smoke passed. CI will run the
complete final collection, including the additional cap control.

## Integrated Phase 8 verification (2026-12-24)

Integration on Phase 7 candidate tree
`ff047e6b9bb190c791f55b6a07639d3a34439da8` preserves the preceding
phase evidence, grouped-overlay rendering, masked sequence explanations
and Phase 9 frontend. The original report markup and print stylesheet
placed the filtered-print warning inside controls hidden by print media.
An active filter can therefore omit findings in print without an explicit
notice on that printed view. The integrated report adds a conditional
print-only warning outside the hidden controls. Current filtered printing,
unfiltered JSON, full finding totals, coverage and policy remain unchanged.
The static regression checks warning placement and active-filter selector,
and the clean example is regenerated from the unchanged JSON reference.

All **459 collected tests** passed in two disjoint file-based local
Linux/Python 3.12 shards: **230 passed in 159.31 seconds** and **229
passed in 119.25 seconds**, zero skips, with the SHA-locked veraPDF
1.30.4 corpus and English/Hindi OCR models configured. All eight focused
report/filter tests passed separately. The exact candidate wheel was
installed independently; all 31 package files matched source bytes.
Fresh-wheel build, exact HTML/JSON sample parity, installed CLI and local
web smoke passed.

The current local Chromium wrapper lacks its executable, and the official
pinned Playwright headless-shell download returned HTTP 403. No new local
browser-rendering result is claimed. The existing hosted Chromium workflow
now explicitly checks the offline source/severity intersection, reset,
unchanged totals and release policy, active-filter print warning, and
unfiltered-print absence of the warning at desktop/mobile viewports.
Hosted verification of this integrated revision remains required; the
previous browser evidence above retains its original provenance.
