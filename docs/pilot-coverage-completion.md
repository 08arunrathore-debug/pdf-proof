# Pilot coverage implementation and verification

This extends the merged OCR/validator work. It does not claim that every PDF
representation is supported or that a human pilot has occurred.

## Implemented improvements

| Area | Supported behavior | Deliberate limit |
| --- | --- | --- |
| Overlay assessment | Four local render states compare glyph contribution with/without a later opaque path or image and with/without overlapping preceding text. Reports contain reference/suppressed glyph-pixel counts and suppression fraction. Transparent images do not report suppression. | Review evidence at bounded resolution, not proof of safe redaction. Patterns, complex transparency and arbitrary malformed PDFs are not covered. |
| Nested locations | Parent Form transforms map text/path bounds into page coordinates, including rotation. Nested overlays use the same renderer. Clipped text still gets no misleading visible box. | Eight levels, 10,000 objects, 20 render candidates per page, 1,200-pixel overlay maximum dimension. Limits fail closed. |
| Reading order | URI/named GoTo Link OBJR, parent-MCID forms, single-anchor replacement wrappers, artifact exclusion, and typed text/image/vector blocks are resolved for the observed reference patterns. Link mapping requires unique page membership and an indirect object. | Other action types, ambiguous replacement spans/links and unsupported tag structures remain explicitly unresolved. Reading-order parsing allows 1,000,000 operators, 10,000 nodes and depth 64, under the existing worker timeout. |
| Privacy fields | Catalog, page and invoked Form XObject XMP metadata are inspected with the existing XML/traversal guards. | Embedded payloads and prior revisions stay outside the initial scope. |
| Contact discovery | International compact numbers and parentheses without trailing spaces are recognized; obvious malformed email locals/domain labels are rejected. | Review heuristic; no claim of complete international telephone/email validation. |
| OCR | Bundled PDFium renders each page in an isolated bounded subprocess. Optional Poppler override remains available. English/Hindi best models are pinned. | 25 pages, 2,400 pixels, 8 MiB, shared timeout; missing models/errors remain distinct, and OCR stays partial. |
| Release gate | `pdfua-machine` scope requires only completed PDF/UA-1 machine validation, with 0 clear / 1 blocking / 2 incomplete or failed. | Accessibility only, explicit validator, no baseline. Full scope still needs reading-order and human review; unrequested privacy does not influence the result. |

The rendering comparisons change PDFium object activation **only in memory**, with
restoration in `finally`. They never regenerate content, save or rewrite source
PDFs. Tests compare both before/after input hashes and rendering pixels, including
failure recovery. A confirmed supplied-term match is separate from its overlay
review observation.

## Baseline migration

The resolver is now `tag-order-v7`; manifest schema stays 1. Baseline owners must
review intended order before issuing a replacement approval:

```sh
pdfproof approve-baseline approved.pdf --out approved-v7.json --confirm-approved
pdfproof check candidate.pdf --checks accessibility --baseline approved.pdf \
  --baseline-approval approved-v7.json --out order.json --html order.html
```

Older resolver approvals are rejected. References locate pages, MCIDs, streams,
widgets or annotations; they are not invented visual text rectangles.

## Verification procedure

```sh
python -m pytest -q
python -m build --wheel
python scripts/smoke_wheel.py
python scripts/prepare_ocr.py --out .venv/ocr-best --languages eng+hin
python scripts/benchmark_ocr.py --ocr /path/to/tesseract --data .venv/ocr-best \
  --out tests/public-corpus/ocr-metrics.json
python scripts/audit_public_corpus.py tests/public-corpus/audit-manifest.json \
  --cli /path/to/installed/pdfproof --out tests/public-corpus/pilot-final-report \
  --validator /path/to/verapdf --ocr /path/to/tesseract --ocr-data .venv/ocr-best
```

Real integration tests require `PDFPROOF_TESSERACT`, `PDFPROOF_OCR_DATA`,
`PDFPROOF_VERAPDF`, and `PDFPROOF_VERAPDF_CORPUS`. CI now provisions real OCR on
Windows, macOS and Linux and runs English and Hindi image-only checks plus the
browser adapter. Its logs record engine versions and OCR-only measurements.

The two synthetic OCR images carry author-generated text with font/source/hash
metadata. No font binary is redistributed. Compare whitespace-normalized OCR
against 52 English and 33 Hindi reference characters; preserve case/punctuation.
These tiny fixtures do not measure real-world precision or document diversity.
The contact controls contain six positives and six negatives. The overlay controls
include text-before/after-path, color/alpha, curves, clipped/non-contributing
paths, opaque/transparent image overlays and transformed forms at all four
rotations. Counts are fixture-scoped.

## Verified results

- Full local suite after the rule-path follow-up: **258 passed**. Wheel build and clean-environment installed
  smoke test passed after these resolver changes.
- Real OCR passed on Linux, Windows and Intel macOS, including English/Hindi
  image-only PDFs and the browser adapter. The two synthetic OCR images each had
  zero character edits, all three phrases found and no absent-control detection
  on each OS. See [versioned OS evidence](pilot-os-ocr-results.json).
- Installed CLI: **10/10** licensed mirrored reference PDFs executed, **10/10**
  completed veraPDF validation without machine-rule failures, and **10/10**
  resolved self-comparison. This includes the nine available reference-suite
  examples and the separate Matterhorn Protocol PDF. Self-comparison verifies
  mapping/identity, not correct spoken order or screen-reader agreement.
- Source URLs, attribution, sizes and hashes are in the
  [reference source lock](../tests/corpus/pdfua-reference-sources.json). The mirror
  is pinned to commit `5edbbfec7f6d6ec5561bcf929683945e54279032` and credits
  the PDF Association under CC BY 4.0. No mirror implementation code was imported.
- [Detailed reference outcomes](verification/pilot-reference-results.json) retain
  the observed coverage reasons and findings without document text.
- Full-scope reports deliberately remain incomplete (exit 2): native/object
  traversal limits, optional OCR and human review still apply. A successful
  reference comparison does not make every module complete.

The [synthetic timing result](verification/pilot-v7-synthetic-benchmark.json)
records 24 installed-environment CLI processes over four generated one-page
fixtures and two scopes. Labeled counts, policy exits and unchanged-input checks
passed. Median times ranged from 1.18 to 2.99 seconds on shared hardware while the
corpus audit ran; these are not production latency targets.

The [installed-wheel corpus summary](verification/pilot-corpus-summary.json)
records **3,042/3,042 completed executions**, 2,995 unique hashes, all **207/207**
labelled term/document pairs across 60 labelled fixtures, 77 completed partial OCR
stages on TB3, 543 resolved self-comparisons, and 297 completed PDF/UA-1 validator
stages. Masking, input integrity and exit consistency checks passed throughout.
Full scope returned 2 for every entry; one encrypted input and one page-limit
input retained explicit inspection errors. Untagged and ambiguous mappings were
not counted as successful comparisons. Detailed local reports stay under
`tests/public-corpus/pilot-final-v7-report/`; private local paths are not published.
These figures measure execution, scoped observations and labelled term presence,
not overall detection accuracy or human accessibility agreement.

## F01–F10 pilot status

| Requirement | Verified pilot behavior | Remaining scope |
| --- | --- | --- |
| F01 | Read-only single/batch scans, hash checks, malformed-file continuation | Bounded input/worker limits |
| F02 | Exact/normalized native and selected object-field matches, including static JavaScript, external-action target strings and XFA packet values; masked evidence, verified locations | Other representations, dynamic XFA rendering/scripts, dynamically generated JavaScript values, un-followed external targets and unlocatable text; OCR review can miss content |
| F03 | Bounded rendered glyph suppression under later opaque paths and image objects | Review only; patterns, complex transparency and arbitrary blend effects remain incomplete |
| F04 | Native-text email/phone discovery with repeated-value groups | Heuristic international formats; no whole-document precision claim |
| F05 | Selected attachment/link/bookmark references; per-page counts of text, image, form, path, shading and other objects; image-only candidates separated from scan classification | Payloads/prior revisions excluded; object contents are not inspected by inventory; image presence is not scan certainty |
| F06 | Pinned real veraPDF rules, failures distinct from runner errors | One upstream fixture expectation unresolved; human checks excluded |
| F07 | Verified reference-pattern mapping, swapped-order regression, approved/hash-bound baselines | Ambiguous tags/anchors explicit; human spoken-order review pending |
| F08 | Observed stage reasons and declared workflow coverage | Full-scope checks remain incomplete |
| F09 | Offline masked JSON/HTML with navigation; anonymous document labels by default | `--include-input-paths` deliberately restores local paths; fingerprints remain present |
| F10 | Independent modules, thresholds, 0/1/2 gates for native-text and machine-only scope | No general PDF safety or conformance gate |


## External and human gates

- The official reference-suite ZIP returned HTTP 403. The independently hosted,
  attributed mirror above was tested; identity with that inaccessible ZIP is not
  claimed.
- The pinned veraPDF RowSpan case still has a rule-identity discrepancy. See the
  [maintainer-ready reproduction](verapdf-rowspan-reproduction.md). No external
  issue or message was posted automatically and no expected result was rewritten.
- Five buyer interviews, two pilot participants, screen-reader agreement,
  independent unfamiliar-user installation and two consecutive customer releases
  require participants. Record actual observations in the
  [acceptance record](pilot-acceptance.md); no synthetic substitutes are allowed.
- Real reviewer-confirmed precision, false blocks and time saved remain unknown.
- The owner must select distribution/licensing terms and authorize any release.
  No release publication or merge is authorized by this implementation work.

## Follow-up rule-path verification

The [RowSpan diagnosis](verapdf-rowspan-reproduction.md) now explains the pinned
validator's table model and records three real-binary controls. They demonstrate
that the original defect is detected under rule 42 and that a relocated span
exercises rule 41. The original filename expectation remains a separate unresolved
upstream question; reviewed rule agreement is not relabelled as 100%. CI now
provisions the pinned fixture and runs these controls on all three OSes.

Homebrew automatic metadata updates are disabled during CI dependency setup,
using its [documented environment setting](https://docs.brew.sh/Manpage#environment).
This reduces unrelated setup work; it does not prove the cause of an existing
long-running hosted job or replace a completed CI result.

## macOS CI dependency-build diagnosis

The [completed macOS Python 3.13 job](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/48802348322/job/150043440766)
passed, but its log shows Homebrew building CMake for 33 minutes, jpeg-turbo for
four minutes, OpenSSL for eight minutes and qpdf for five minutes. Homebrew no
longer supplied bottles for that Intel configuration. This explains the long
native-setup stage; automatic metadata updates alone were not the full cause.

The [macOS setup helper](../scripts/prepare_macos_qpdf.py) now verifies the official
qpdf 12.4.3 source archive SHA-256, uses the runner's existing CMake/compiler/zlib
and jpeg-turbo, and builds only the shared qpdf library. It installs into private
job storage and exports header/link/runtime paths for pikepdf. No system package
is upgraded. The [supported qpdf native crypto configuration](https://qpdf.readthedocs.io/en/stable/installation.html#build-time-crypto-selection)
avoids an unrelated OpenSSL upgrade; all PDF Proof tests still run, including
password/encryption handling. Unit guards check missing runner headers, bad
checksums, bounded subprocesses and the shared-only build sequence. A real macOS
CI result is still required; Linux unit mocks are not evidence of a native build.

## macOS OCR provisioning follow-up

[Run 48817373374](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/48817373374)
passed eight jobs, including both macOS Python versions, real Linux/Windows OCR,
and the macOS validator/RowSpan checks. Its final macOS OCR setup failed before
OCR tests: Homebrew attempted unrelated dependency source downloads from
`ftp.gnu.org`, timed out repeatedly, then failed creating a lock directory.
This is recorded as a CI provisioning failure, not an OCR accuracy failure.

macOS CI now uses [setup-micromamba v3](https://github.com/mamba-org/setup-micromamba)
and the prebuilt conda-forge Intel package `tesseract=5.5.3=hf76ddcb_0` in a private
environment. No shell activation or Python substitution is performed. The action's
environment-path output selects the exact executable through
`PDFPROOF_TESSERACT`; the OCR test driver honors it before PATH discovery. The
existing pinned English/Hindi best models and real browser/CLI tests remain
required. This CI environment is not shipped in the Python wheel; ordinary local
engine provisioning remains an operator choice. Fresh CI results must verify the
new package path and dynamic libraries before calling the macOS OCR check passed.
