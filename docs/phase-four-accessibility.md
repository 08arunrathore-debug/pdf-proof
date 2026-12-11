# Phase 4 accessibility verification and review

Phase 4 engineering covers optional PDF/UA-1 machine validation and a constrained
reading-order regression check. It does not establish PDF/UA conformance or full
accessibility. The human agreement exit gate remains pending until a reviewer
records the screen-reader result below. Buyer and pilot interviews are separate.

## Automated coverage

| Example | Expected outcome | Verification |
|---|---|---|
| Synthetic approved against itself; corrected against approved | Compared, no order change | Installed-wheel smoke check |
| Visually identical swapped tags | `A11Y-ORDER-001`, `order_changed`, page/MCID references | Render-equality tests and installed-wheel JSON/HTML |
| Two columns and a sidebar | Five ordered blocks; swapped middle blocks localized | `tests/test_phase_one_columns.py` |
| Ordinary text edit | `content_or_order_changed`; cannot rule out concurrent order edits | `tests/test_engine.py` |
| Nested structure, TJ, replacement text, tagged image, explicit uniquely invoked form MCR | Supported within resolver constraints | `tests/test_spike.py` |
| Duplicate blocks with stable unique page/MCID/stream references | Compared with `A11Y-ORDER-002` review warning | `tests/test_engine.py` |
| Renumbered ambiguous duplicates | `ambiguous_duplicate_blocks` | `tests/test_engine.py` |
| Nested MCIDs, repeated marked content, ambiguous replacement text | Specific incomplete reason; no order conclusion or baseline approval | `tests/test_phase_four_accessibility.py` |
| Reused tagged form or cyclic form references | Resolver rejects ambiguous mapping | `tests/test_spike.py` |
| Public veraPDF pass/fail PDFs | Completed validator stage; fail has `veraPDF:7.2:2`, count 3 | Real-corpus test, including CLI JSON/HTML |
| Local BPG math reference against itself | 595 references, `page_mcid_assisted`, review warning | Local-only evaluation; file not redistributed |

All accessibility workflows still exit **2**, even when veraPDF completes and the
supported sequence is unchanged. Human checks and general mapping remain incomplete.
`A11Y-ORDER-001` and `002` are review findings. No paragraph text or image anchor
hashes are emitted. Page/MCID references are structural locations, not verified
visual rectangles. An unresolved comparison does not mean unchanged order.

The current resolver remains `tag-order-v4`; this phase changes error reporting,
not matching semantics. Existing v4 approval manifests remain valid. A changed
baseline hash or older resolver manifest requires human review and reapproval.

## Reproduce the installed demo

Run from the repository after installing the wheel (see the README). Use a separate
output directory; inputs are never modified by checks. Generate only the synthetic
fixtures with `python -m spike.fixtures`.

```sh
pdfproof approve-baseline fixtures/approved.pdf --out approved-v4.json --confirm-approved
pdfproof check fixtures/order-swapped.pdf --checks accessibility --baseline fixtures/approved.pdf --baseline-approval approved-v4.json --out order.json --html order.html
pdfproof check fixtures/corrected.pdf --checks accessibility --baseline fixtures/approved.pdf --baseline-approval approved-v4.json --out corrected.json --html corrected.html
```

The check commands intentionally return 2. The swapped report must show
`order_changed` and page 1, MCIDs 0/1; the corrected report must contain no
`A11Y-ORDER-001`. Approval above is appropriate for synthetic test automation only;
publisher baselines require the intended order to be reviewed first.

For both modules, put `SYNTHETIC-ID-4826` in a private UTF-8 terms file, then run:

```sh
pdfproof check fixtures/defective.pdf --checks privacy,accessibility --terms terms.txt --baseline fixtures/approved.pdf --baseline-approval approved-v4.json --out combined.json --html combined.html
```

Expect a confirmed masked term finding plus an order review finding, and exit 2.
After checking `fixtures/corrected.pdf` with the same arguments, those defects
should be absent. Full coverage remains partial. For real validator setup,
fixture hashes, commands and rule results see [corpus validation](verapdf-corpus-validation.md).

## Human agreement gate (pending)

A reviewer should open the synthetic approved, swapped and corrected PDFs in a
PDF reader with a screen reader on their normal OS. Record OS, reader and screen
reader versions, date, file SHA-256, spoken paragraph order, and whether it agrees
with the tagged sequence. Expected approved/corrected order is “First paragraph”
then “Second paragraph”; swapped tags reverse these while rendered pixels stay
the same. Also try the two-column/sidebar fixture when available from the test.
If the reader ignores the synthetic tags or cannot read the fixture, record that
as unresolved rather than agreement. These small fixtures do not claim PDF/UA
conformance. Repeat with a representative approved publisher export before a pilot.

Record reviewer name, observed sequence, expected sequence, agreement or disagreement,
and rationale. Add a synthetic reproduction of disagreements to the test corpus.
No such human review has been performed by this implementation run.


Later update: the [public corpus audit](public-corpus-audit.md) introduces
`tag-order-v5` for verified widget OBJR references and explicit unsupported object
reference reporting. The version-4 evidence above is historical; baseline
approvals must be recreated after human review for version 5.


Current update: resolver `tag-order-v7` adds verified URI Link OBJR mappings.
The v4/v5 statements above record earlier engineering evidence. Reapprove
baselines after human review with the current CLI; see the
[current runbook](private-pilot.md#current-pilot-verification-extension).
