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
- PR #53 is merged as main 65fad9e and integrated into this branch; no merge
  authorization is inferred for PR #54.

Broader field representations remain Phase 3 work.

## Subsequent phases — ordered dependencies

| Phase | Remaining work and acceptance evidence |
| --- | --- |
| 2 Validator | Re-run all 297 locked UA-1 cases; retain raw-output parity and unresolved RowSpan discrepancy; inspect official newer-profile support |
| 3 Content | Representation-by-representation fixtures, inspected-versus-inventoried semantics, cross-object matching and bounded optional-content coverage |
| 4 Redaction | Extend supported paint/clip/transformation evidence with approved/defective pairs; preserve distinction between confirmed matches and visual observations |
| 5 OCR | Real labeled occurrence metrics, WER/CER, rotation/deskew/noise variants, English/Hindi and measured time/memory; independent model comparison |
| 6 Accessibility | Broader supported structure mappings, change explanations, baseline integrity and explicit ambiguity; human AT evidence remains pending |
| 7 Corpus | Versioned ground truth and development/calibration/holdout separation, hash/near-duplicate grouping, independent accuracy denominators |
| 8 Reports | Profile-aware filters, policy examples, schema migration, exact provenance and remediation; retain masking |
| 9 Frontend | Seven profiles, batch/per-document progress, subprocess cancellation and cleanup, retry, report filtering/download, keyboard/preferences/responsive controls, and real Chromium desktop/mobile interactions implemented. Page preview/navigation and page-level progress remain unsupported |
| 10 Hardening | Implemented bounded worker terminate/kill cleanup and failure isolation; reproducible sampled memory/temp-storage benchmarks cover page-count, table, nested tagged, image, OCR and mixed-batch synthetic inputs. Real-document and long-run budgets remain unmeasured |
| 11 Packaging | Fresh-wheel/source parity and real Linux/Windows/macOS validator/OCR checks for the final integrated revision |
| 12 Handoff | Guides/templates/acceptance evidence with customer interviews, live exports, AT review and paid pilot explicitly human-dependent |

Phase 9 implementation is in a separate branch/PR from updated main; see [the frontend workflow record](docs/phase-nine-frontend-workflow.md).

Phase 10 evidence and current limitations are recorded in [the performance and reliability checkpoint](docs/phase-ten-performance-reliability.md) and its [measurement JSON](docs/verification/phase-ten-resource-benchmark.json).

Each phase must start from updated main and have a separately reviewed PR.
Merging requires explicit authorization and passing required checks. The current
work does not publish a release or claim universal privacy/accessibility safety.
