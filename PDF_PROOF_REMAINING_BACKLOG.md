# Remaining implementation backlog

Status: active. Phase sequence follows the attached twelve-phase brief.
No overall completion percentage is asserted until the repository-wide audit
has finished; historical percentages are not current measurements.

## Phase 1 — coverage architecture (implemented within declared scopes)

Implemented on `feat/inspection-coverage-engine`: fail-closed release policy,
seven explicit profiles, mandatory-stage derivation, missing-stage handling,
blocking-finding precedence, additive schema 0.2 and scoped HTML summary.

The draft blockers are implemented:

- Selected-field traversal records verified indirect object references, including
  objects with no findings. References identify inspected containers, not a
  promise that every byte of those objects was inspected. The 256-reference
  reporting cap is explicit and does not stop the content traversal.
- All eleven selected-field families report measured completion, scoped presence
  and applicability. Only fully observed absence may exclude selected-field
  content from the applicable-stage denominator. Failures remain unknown.

Full-document representations remain limited as shown in the coverage matrix.
The repository-wide audit and later phases are separate outstanding work.

Verified in this checkpoint:

- Standard privacy derives completion from observed selected-field traversal.
- All seven profiles are exercised through installed commands, including real
  veraPDF, an explicitly approved synthetic baseline and real configured OCR.
- Real English/Hindi and browser OCR execute with local best models.
- Failed workers retain unknown applicability and unavailable stage timings.
- PR #53 is merged as main 65fad9e and integrated into this branch; PR #54 subsequently merged as `4b3e9cb` after all nine checks passed.

Broader field representations remain Phase 3 work.

## Subsequent phases — ordered dependencies

| Phase | Remaining work and acceptance evidence |
| --- | --- |
| 2 Validator | Verified all 297 locked UA-1 cases: full raw-output parity, 296/297 reviewed expectation agreement, unresolved upstream RowSpan question retained; UA-2/WTPDF investigated separately. See docs/phase-two-validator-verification.md; PR #55 merged at `d03d256` after all ten integrated CI jobs passed |
| 3 Content | Scoped extension implemented: 13 selected families, native annotation appearances, mixed XMP and associated-reference inventory; 22 paired outcomes verified. General bidirectional reconstruction, exhaustive optional layers and arbitrary font programs remain unsupported; see [Phase 3 evidence](docs/phase-three-content-coverage.md); PR #56 merged at `32f9b03` after all ten integration checks passed |
| 4 Redaction | Grouped opaque-path suppression implemented with 16 labelled rotation/clip controls; confirmed matches remain separate. Transparency, image overlays and exact glyph attribution remain partial; see [Phase 4 evidence](docs/phase-four-grouped-redaction.md) |
| 5 OCR | 26 labelled synthetic stress cases, 104 measured configurations, CER/WER/occurrence metrics and optional bounded rotation candidates implemented; real holdouts, automatic deskew and independent engine comparison remain; see [Phase 5 evidence](docs/phase-five-ocr-quality.md) |
| 6 Accessibility | Masked per-change insertion/removal/replacement/reorder explanations and explicit mixed-change ambiguity implemented; self/swapped/32-page reference controls verified. Broader tag semantics and human AT evidence remain; see [Phase 6 evidence](docs/phase-six-change-explanations.md) |
| 7 Corpus | Conservative source/exact-duplicate partition and supervised-eligibility gate implemented; 3,033-entry metadata inventory verified. Reviewed near-duplicate/license/label provenance and independent holdout results remain; see [Phase 7 evidence](docs/phase-seven-corpus-partitions.md) |
| 8 Reports | Script-free document/severity/page/rule/source/type/module-coverage filters implemented; keyboard desktop/mobile checks verified. Pointer-host automation, broader provenance/remediation and complete profile CI examples remain; see [Phase 8 evidence](docs/phase-eight-report-filters.md) |
| 9 Frontend | Seven profiles, batch/per-document progress, subprocess cancellation and cleanup, retry, report filtering/download, keyboard/preferences/responsive controls, and real Chromium desktop/mobile interactions implemented. Page preview/navigation and page-level progress remain unsupported |
| 10 Hardening | Implemented bounded worker terminate/kill cleanup and failure isolation; reproducible sampled memory/temp-storage benchmarks cover page-count, table, nested tagged, image, OCR and mixed-batch synthetic inputs. Real-document and long-run budgets remain unmeasured |
| 11 Packaging | Implemented a no-network `pdfproof doctor`, clean-wheel doctor/UI smoke and exact install handoff. The wheel remains the supported pilot format; no external OCR/veraPDF/models are bundled. Hosted Windows/macOS validation and distribution notice review remain pending |
| 12 Handoff | Guides/templates/acceptance evidence with customer interviews, live exports, AT review and paid pilot explicitly human-dependent |

Phase 9 was merged in PR #63; see [the frontend workflow record](docs/phase-nine-frontend-workflow.md).

Phase 10 evidence and current limitations are recorded in [the performance and reliability checkpoint](docs/phase-ten-performance-reliability.md) and its [historical measurement JSON](docs/verification/phase-ten-resource-benchmark.json) and [integrated qualification measurement JSON](docs/verification/phase-ten-integrated-resource-benchmark.json).

Each phase must start from updated main and have a separately reviewed PR.
Merging requires explicit authorization and passing required checks. The current
work does not publish a release or claim universal privacy/accessibility safety.
