# veraPDF corpus validation

For the expanded 297-case PDF/UA-1 corpus audit and current `tag-order-v5`
behavior, see [public corpus audit](public-corpus-audit.md). The smaller runs
and resolver histories below retain their original scope and versions.

Verified locally on Linux with veraPDF 1.30.4 (core and validation-model 1.30.4) and Java 25. The public [veraPDF corpus](https://github.com/veraPDF/veraPDF-corpus) is licensed CC BY 4.0; these files are referenced, not redistributed here. Source commit: `bb75f4f0073d9350dfd058c0162a367e6fadf25e`.

| Fixture | SHA-256 | Expected and observed |
|---|---|---|
| [7.2-t02-pass-a.pdf](https://github.com/veraPDF/veraPDF-corpus/blob/bb75f4f0073d9350dfd058c0162a367e6fadf25e/PDF_UA-1/7.2%20Text/7.2-t02-pass-a.pdf) | `d23e975cd682506ff027f16a56ae00e19abbfce47083881def90c003bc1da000` | veraPDF exit 0; no failed rules; runner completed with no findings |
| [7.2-t02-fail-a.pdf](https://github.com/veraPDF/veraPDF-corpus/blob/bb75f4f0073d9350dfd058c0162a367e6fadf25e/PDF_UA-1/7.2%20Text/7.2-t02-fail-a.pdf) | `13b1bb2783599efec203a9080a4233d71c6e45d9f2a8403fdaa7e61049f37500` | veraPDF exit 1; rule `ISO 14289-1:2014`, clause `7.2`, test `2`, 3 failed checks; runner completed with `veraPDF:7.2:2` count 3 |

The command used for each downloaded fixture was:

```sh
verapdf --format xml --flavour ua1 /path/to/fixture.pdf > report.xml
```

The runner parsed both actual XML outputs. A failed PDF/UA rule is a completed validation with a finding; a missing executable, version mismatch, timeout, invalid output, or execution failure is an incomplete validation. The merged Phase 3 PR workflow [47136026665](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/47136026665) passed its real-validator jobs on Windows, macOS and Linux. That is evidence for that commit and pinned corpus, not every PDF or platform configuration.

## Reading-order observations

With the earlier `tag-order-v1` resolver, comparing the generated `approved.pdf` to itself resolved 2 blocks with no changes; comparing `order-swapped.pdf` against it resolved 2 blocks with 2 change groups. The public `7.2-t02-pass-a.pdf` compared to itself resolved 4 blocks with no changes. The locally supplied `BPG-Math-in-PDF.pdf` compared to itself returned `unsupported nested content`; it was not included in this repository or treated as a successful comparison. No screen-reader or human review is implied by these machine checks.

Comparisons whose complete unique text-block sets are equal but whose sequence differs are labelled `order_changed`. Changes to the text-block set are labelled `content_or_order_changed`, because a content revision may also move blocks. Duplicate text blocks or unsupported nested content remain unresolved. These were the results before the resolver changed; version 1 approval manifests are no longer compatible with the current resolver.

The `real-verapdf` CI matrix installs the pinned 1.30.4 distribution and downloads these two fixtures on Linux, Windows and macOS. The installer archive and fixtures are verified against SHA-256 before use. The real-corpus test is required in that matrix; it is skipped in ordinary local test runs unless `PDFPROOF_VERAPDF` and `PDFPROOF_VERAPDF_CORPUS` are set. Matrix configuration is not itself evidence that a platform has passed; check the actual job results.


With `tag-order-v2`, the local math reference maps 595 blocks across 15 pages, including two tagged images, but comparing it to itself remains unresolved because 200 repeated anchors make text-only alignment ambiguous. The file is still not redistributed and no human or screen-reader review is implied. Since resolver semantics changed, `tag-order-v1` approval manifests must be replaced after human re-review using `pdfproof approve-baseline approved.pdf --out approved-v2.json --confirm-approved`.


With `tag-order-v3`, the local math reference compares to itself with 595 block references using page/MCID-assisted matching, and emits a review finding because repeated references may be reassigned by an exporter. Full accessibility coverage remains partial. Explicit form-stream references are supported only for uniquely invoked tagged forms; reused forms or mismatched/ambiguous references fail closed. Reapprove earlier baseline manifests only after human review using `pdfproof approve-baseline approved.pdf --out approved-v3.json --confirm-approved`.

`tag-order-v4` additionally permits unrelated unique blocks to change while duplicate block references remain uniquely matched. Earlier manifests require human review and reapproval using `pdfproof approve-baseline approved.pdf --out approved-v4.json --confirm-approved`. Reference-assisted matches remain review items and ambiguous duplicates still fail closed.

## Phase 4 revalidation

On Linux, reran the real 1.30.4 binary against both checksum-pinned fixtures.
The expected pass and fail outcomes above were reproduced. The real-corpus test
now also runs each through the CLI and asserts the validator stage, rule counts,
JSON, HTML, independent module coverage and exit 2. The public pass fixture
compares to itself as four blocks without an order finding.

Reran the local math reference with v4: 595 block references, status `compared`,
alignment `page_mcid_assisted`, and review rule `A11Y-ORDER-002`. No order-change
finding is produced against itself. This does not demonstrate human agreement.
The local PDF and its reports are not committed.

```sh
export PDFPROOF_VERAPDF=/absolute/path/to/verapdf
export PDFPROOF_VERAPDF_CORPUS=/directory/containing/pinned/fixtures
python -m pytest -q tests/test_verapdf.py
pdfproof check tests/test_docs/BPG-Math-in-PDF.pdf --checks accessibility --baseline tests/test_docs/BPG-Math-in-PDF.pdf --out math.json --html math.html
```

The second command requires the user-provided reference and returns 2. To prepare
the pinned binary and fixtures as CI does, use `python scripts/prepare_verapdf_ci.py`
with `RUNNER_TEMP` and `GITHUB_ENV` pointing to writable local paths. Java is required.
See [Phase 4](phase-four-accessibility.md) for supported and unresolved patterns.
