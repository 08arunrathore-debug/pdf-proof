# Phase 6 checkpoint — masked tagged-sequence change explanations

The original independent Phase 6 branch started from main `4b3e9cb`.
The historical controls below describe that checkpoint. The integrated
revision retains the Phase 2–5 and Phase 9 functionality; its actual
verification is recorded separately.

## Implemented behavior

Each existing reading-order diff now has `explanation_version: sequence-diff-v1`
and a machine-readable explanation, also rendered in offline HTML:

| Explanation | Observed evidence |
| --- | --- |
| `inserted_content` | Inserted sequence keys are absent from the approved sequence |
| `removed_content` | Removed sequence keys are absent from the candidate sequence |
| `replaced_content` | Old keys disappeared and new keys did not exist before |
| `reordered_content` | Complete before/after content multisets agree; their sequence differs |
| `ambiguous_content_or_order_change` | Mixed change cannot support one of the narrower explanations |

Keys are internal kind/text comparisons; text and keys never enter the change
report. Published references contain verified page/MCID or object-container
references only. A replacement is an observed sequence edit, not proof that two
logical paragraphs have the same identity. Insertions/deletions in a move are
not presented as independently verified new/removed content when alignment is
ambiguous. Existing global `unchanged`, `order_changed`, and
`content_or_order_changed` classifications remain compatible.

The tagged extractor, alignment, duplicate-anchor checks, baseline hash checks,
approval schema 1 and `tag-order-v7` resolver have not changed. Existing approved
manifests do not require reapproval for this additive explanation change. Any
future extractor/alignment semantic change still requires a new resolver version.

## Verified controls

Six new actual-PDF tests cover self, insertion, deletion, replacement, reorder
and combined move/edit outcomes, masked references and unchanged input hashes.
Together with existing complex-reference tests, 23 focused tests passed.

[The recorded controls](verification/phase-six-order-controls.json) also verify:

- The approved synthetic PDF against itself is unchanged.
- The swapped tag-order pair has identical rendered pixel hashes but produces
  `order_changed`, with `reordered_content` explanations.
- The SHA-locked public Matterhorn Protocol 1.1 and Danish magazine reference
  PDFs both self-compare through the installed CLI. The magazine spans 32 pages
  and uses duplicate-anchor reference alignment. All input hashes remain equal.
- Both public runs return incomplete exit 2; baselines are not human-approved.
  A successful self-comparison is resolver stability, not correct reading order
  or accessibility certification.

Public sources retain their existing revision/hash/license lock in
[the reference-source manifest](../tests/corpus/pdfua-reference-sources.json).
The record redistributes only numeric references and source attribution, not
PDF text or third-party PDFs.

## Human review procedure and limits

[W3C PDF3](https://www.w3.org/WAI/WCAG22/Techniques/pdf/PDF3) describes checking
meaningful reading sequence and keyboard focus order. A baseline comparison
cannot substitute for that review. Use the existing
[pilot acceptance record](pilot-acceptance.md):

1. Record OS, PDF reader, screen reader and versions; use a real supported
   environment (for example NVDA/JAWS or VoiceOver), not extraction simulation.
2. Read the approved reference in sequence. Check headings, columns, lists,
   table headers, captions, footnotes and cross-page transitions against the
   intended meaning. Record expected and observed sequences and unresolved items.
3. Traverse form fields and links with the keyboard; record tab order separately
   from reading order. Confirm focus names and usable activation.
4. Review candidate changes at the reported page/MCID or object references.
   Ambiguous mappings require direct inspection, never silent approval.
5. Only after a human approves the intended sequence, create a new baseline
   approval manifest. Re-exporting or changing any baseline bytes invalidates
   the previous hash approval.

No screen-reader or human results are claimed here. This does not add general
role-map interpretation, table semantic correctness, arbitrary nested replacement
resolution, visual block coordinates or unsupported tag patterns. Their existing
unresolved outcomes remain explicit. Phase 6 remains partial for those broader
requirements.

Configured local full suite: **320 passed, zero skips, 88.24 seconds**.
Real veraPDF and English/Hindi OCR were enabled. Fresh wheel/source parity,
legacy reference reports, installed privacy/accessibility commands and web upload
smoke passed. Cross-platform CI is recorded separately in the PR.

## CI provisioning follow-up

The macOS real-validator job in run 50436544585 failed before validation: DNS
resolution for the official pinned installer host failed. The download helper
now retries transient DNS/connection/timeout/incomplete-read failures and selected
transient HTTP responses at most four times, with 1/2/4-second backoff.
Permanent HTTP errors, TLS verification failures and checksum/size mismatches
still fail. Installer/version/hash pins and all required validation jobs remain
unchanged. Provisioning is now behind a main guard so its helper can be tested
without downloading or invoking Java at import.

Fourteen downloader/sequence checks passed. Both real corpus/RowSpan integration
checks passed in 17.87 seconds. The official endpoint was reachable locally
after the runner failure. Updated macOS CI remains authoritative for that OS.

## Integrated Phase 6 verification (2026-12-24)

Integration on Phase 5 candidate tree
`03786a8b94680da60bfed40f2e8700a138d06009`, retaining the earlier phases
and Phase 9 frontend, collected **443 tests**. The full configured local
Linux/Python 3.12 suite ran in two disjoint file-based shards: **222 passed
in 322.77 seconds** and **221 passed in 306.12 seconds**, zero skips.
Pinned veraPDF 1.30.4, locked corpus fixtures and English/Hindi OCR models
were enabled. All 14 focused sequence/downloader tests passed separately;
the fresh-wheel build, source parity, installed CLI, and local web smoke
also passed. The same cross-platform hosted matrix and Chromium workflow
remain required for this integrated revision.

A separate synthetic tagged-PDF reorder control confirmed two
`sequence-diff-v1` reordered-content explanations in JSON and HTML.
Approval schema 1 and `tag-order-v7` were unchanged and the approval
verified; both original PDF hashes remained identical, paragraph text was
absent from JSON/HTML and process output, and the scoped CLI returned
incomplete exit 2. No human accessibility validation or new public-document
benchmark is claimed. The historical public and synthetic evidence above
retains its original checkpoint provenance.
