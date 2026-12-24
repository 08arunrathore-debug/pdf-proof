# Phase 2 — pinned validator verification

Starting main: `4b3e9cb3c186a5547eddbdb05949f97b3b9415de`.
This phase preserves the seven inspection profiles and their release policy.
It does not implement PDF/UA-2 inspection or change fixture expectations.

## Audit safeguards

The developer corpus verifier now requires the entire UA-1 subset of the
checked-in [source lock](../tests/corpus/public-sources.json), exactly once,
with matching source paths, revisions and hashes. A partial, duplicated or
relabelled manifest fails before any validator process starts. Local paths may
point to an existing cache; the cache itself is not new ground truth.

Each completed case records the actual XML build versions and profile,
SHA-256 of raw XML, failed-check totals, individual failed rule IDs/counts,
validator exit status, elapsed duration and unchanged input fingerprint.
Timeouts, missing validator, unreadable input, wrong validator version and
invalid reports remain unsuccessful executions. An unresolved fixture
expectation remains distinct from an execution/parser failure.

The production parser additionally rejects duplicate failed-rule identities
and unknown rule states, and cross-checks XML aggregate failed-rule and
failed-check totals against the individual findings. These malformed reports must not silently become
apparently complete validation. Reports from a different profile remain
rejected. No rule is substituted to satisfy a filename-derived expectation.

## Independent source review

Reviewed the official [UA-1 rules](https://github.com/veraPDF/veraPDF-validation-profiles/wiki/PDFUA-Part-1-rules)
and the pinned [table model implementation](https://github.com/veraPDF/veraPDF-validation/blob/b9ee5a3388ef7a888b53ba8958198801d2921083/validation-model/src/main/java/org/verapdf/gf/model/impl/pd/gfse/GFSETable.java).
Rule 7.2:41 concerns consistency of row counts across columns, including spans;
7.2:42 concerns consistency of column counts across rows, including spans.
The first-cell span affects the model's derived table dimensions and its
subsequent occupied-cell traversal. Existing three-case controls reproduce
that distinction. This supports retaining emitted rule 42 and leaving the
original filename expectation unresolved. It does not independently establish
which behavior the maintainers intend for this malformed fixture.

The [upstream reproduction](verapdf-rowspan-reproduction.md) stays prepared and
unposted. Neither source PDFs nor the historical expectation lock are changed.
No inference of full human accessibility follows from machine validation.

## Newer profile investigation

The official [validation documentation](https://docs.verapdf.org/validation/)
separates UA-1, UA-2 and WTPDF. The pinned 1.30.4 executable's own `--help`
lists `ua1`, `ua2`, `wt1a` and `wt1r`. A local `--flavour ua2` probe on the
existing UA-1 pass fixture emits `PDF/UA-2 + Tagged PDF validation profile`.
That is profile-execution evidence, not a labelled UA-2 conformance test.

PDF Proof deliberately accepts only its pinned UA-1 profile and
`ISO 14289-1:2014` rule specification. UA-2 uses a different standard and rule
namespace; it needs its own locked corpus, expectations, schema/CLI contract,
parser tests and real-binary verification before integration. WTPDF accessibility
and reuse likewise need separate contracts. Do not feed their outputs into the
UA-1 parser or merge their accuracy denominators.

## Reproduction

From the repository root with dependencies and Java installed:

```sh
python -m scripts.verify_verapdf_corpus tests/public-corpus/audit-manifest.json \
  --validator /absolute/path/to/verapdf --out ua1-verification.json
python -m scripts.diagnose_verapdf_rowspan /path/to/7.2-t41-fail-a.pdf \
  --validator /absolute/path/to/verapdf --out rowspan-controls.json
```

The first command returns 1 while a reviewed expectation is unresolved, even if
all parser comparisons pass. The second returns 0 only if all three independent
controls pass and the original fingerprint remains unchanged. The commands
never write to an input PDF. Output paths cannot overwrite the corpus locks,
source manifest, executable or audited PDFs.

## Verified results — 2026-12-13

The final real-binary [297-case record](verification/phase-two-validator-results.json)
uses the [recorded environment and code fingerprints](verification/phase-two-validator-environment.json).

| Measure | Observed result |
| --- | --- |
| Completed validator executions | 297/297 |
| Raw XML/parser rule-ID and failed-check-count parity | 297/297 (100%) |
| Execution/parser failures | 0 |
| Original PDF fingerprints unchanged | 297/297 |
| Historical filename-derived expectation agreement | 285/297 (95.96%) |
| Source-reviewed expectation agreement | 296/297 (99.66%) |
| Independent RowSpan controls | 3/3; original unchanged |
| Final configured full suite | 322 passed, zero skips, 385.28 seconds |
| Final wheel build and fresh-install CLI/browser smoke | Passed |
| Compile and diff checks | Passed |

The audit command returned **1**, as designed: the original RowSpan expectation
remains unresolved. All 297 executions completed successfully; this nonzero
status is not a parser failure. Both core and validation-model report version
1.30.4 for every case. These percentages measure output preservation and fixture
expectation agreement, not end-user accessibility accuracy or certification.
The [fresh RowSpan controls](verification/phase-two-rowspan.json) reproduce rule
42 for the original and rule 41 when the excessive span is moved to the second
header cell. The upstream question remains unposted and unresolved.

An initial test attempt used an older checkout's installed command and failed
profile argument checks (15 failures, 160 passes before interruption). Its log
is retained locally. Reinstalling the branch's wheel into a new environment
eliminated that mismatch: 318 tests passed before the final four aggregate-count
cases were added, then all 322 passed in the final configured run. A pre-final
corpus attempt was superseded after parser hardening; it is not included in the
297-case denominator. No unsuccessful result was relabelled as a pass.

Cross-platform CI is attached to PR #55. Linux/Windows checks and all three
real-validator/OCR OS jobs passed on runtime commit `8429801`; the two remaining
macOS unit/build jobs were still running when this record was written. Check
the final PR head separately before merging. No release is published by this phase.
