# Public corpus audit and privacy hardening

This audit exercises the installed wheel against the public sources requested for
PDF Proof. A completed test means the command ran and its JSON, HTML, exit status,
masking, and unchanged input fingerprint were checked. It is **not** a document
safety or accessibility certificate. The full inspection scope remains incomplete
and returns 2, including when a blocking match was preserved.

## Sources and reproducibility

The [source lock](../tests/corpus/public-sources.json) records every public PDF's
exact URL, repository revision, SHA-256 and size. Public upstream term lists and the 60 available TB3 ground-truth JSON files are
referenced by URL and hash, rather than copied into reports or source control.
Third-party PDFs and detailed local reports are ignored by Git.

| Requested source | PDFs retrieved | Revision or source |
| --- | ---: | --- |
| [Free Law Project x-ray](https://github.com/freelawproject/x-ray) | 27 | `4b4f5a9c77c78175eff4bb453f1047b8197ef9f5` |
| [Smart Redact samples](https://github.com/pdf-tools/smart-redact-samples) | 1 | `e9bebe66874cb89cedc88fb9419c18ce2b076d78` |
| [TB3 PDF redactor](https://github.com/Amsozzer1/tb3-pdf-redactor) | 77 | `f5a47e3095f24e7be64ccfdd66fd8d4efd66b3d3`; includes variants of the same cases |
| [PDF redaction API](https://github.com/StabRise/pdf-redaction-api) | 12 | `60cb15fb3d682cefe82cd09549147f6007741880`; includes SampleWithFace.pdf and duplicate example copies |
| [W3C PDF3](https://www.w3.org/WAI/WCAG22/Techniques/pdf/PDF3) | 3 | The Word/OpenOffice two-column PDFs and interactive form example; pinned by content hash |
| [PDF/UA reference suite 1.1](https://pdfa.org/resource/pdfua-reference-suite/) | Unavailable | [Official ZIP](https://pdfa.org/wp-content/uploads/2024/02/PDFUA-Reference-Files_1-1_2024_02.zip) download returned HTTP 403, including a normal browser User-Agent; no suite result is claimed |
| [veraPDF corpus](https://github.com/veraPDF/veraPDF-corpus) | 2,906 | `bb75f4f0073d9350dfd058c0162a367e6fadf25e` |
| [PDF 2.0 examples](https://github.com/pdf-association/pdf20examples) | 7 | `c20f2c17bfcc4baab7cfe62e70fae64caf14d5fa` |
| [PDF corpora index](https://github.com/pdf-association/pdf-corpora) | 0 | `3667ffcebae32f29457edc3a02e4336157206784`; an index of external datasets, with no tracked PDFs; linked multi-million-file datasets were not recursively downloaded |

There are 3,033 public source entries. Nine existing locally supplied PDFs were
also included, giving 3,042 test invocations and 2,995 distinct content hashes.
Sources are kept separate even when their bytes match. Existing local documents
were fingerprinted and retained in place. The existing local math reference is
not treated as a downloaded copy of suite 1.1.

```sh
python -m venv .venv-audit
# POSIX; on Windows use .venv-audit/Scripts/python.exe and pdfproof.exe.
.venv-audit/bin/python -m pip install build
.venv-audit/bin/python -m build --wheel
.venv-audit/bin/python -m pip install dist/pdf_proof_spike-0.1.0-py3-none-any.whl
.venv-audit/bin/python scripts/fetch_public_corpus.py
.venv-audit/bin/python scripts/audit_public_corpus.py tests/public-corpus/manifest.json \
  --cli .venv-audit/bin/pdfproof --out tests/public-corpus/report \
  --validator /absolute/path/to/verapdf --ocr /absolute/path/to/tesseract --workers 4
```

The fetch command requires network access. The audit runs locally without network
access. For this run, the existing nine local PDFs were appended to the generated
manifest, with `repo = Existing local test PDFs` and their recorded hashes. The
runner compares each candidate to itself; that checks resolver stability, not
correct order or a human-approved revision. Existing swapped-order and baseline
approval regression tests supply that separate evidence.

The runner enables real veraPDF 1.30.4 only for the 297 PDF_UA-1 fixtures. PDF/A
and PDF/UA-2 fixture filenames are not PDF/UA-1 ground truth. For each PDF_UA-1
case, the rule named in its filename is checked: a `pass` fixture must not fail
that rule; a `fail` fixture must fail it. Other rules can still fail a `pass`
fixture. Validator version, execution, timeout and parser failures remain separate
from completed rule failures. The direct invocation is:

```sh
verapdf --format xml --flavour ua1 fixture.pdf
```

The 77 TB3 inputs have upstream supplied-term lists. Sixty also have source-verified
occurrence labels. These labels support a term-presence comparison (at least one
observation per planted term), not per-occurrence recall or general privacy
certification. Supplied terms absent from the occurrence labels are not treated
as missed leaks. Additional observed terms are recorded for review, not called
false positives without inspection. Other sources use an absent
synthetic canary to test robustness, inventory, masking and coverage. Those
canary runs do not measure redaction detection recall. In particular, the x-ray
suite's own pixel-based detector assertions are not claimed as PDF Proof passes.
SampleWithFace.pdf is a robustness test; PDF Proof does not detect or redact faces.

## Implemented changes

- Inspect form labels, tooltips, mapping names and choice options, including
  orphan widget values; annotation identifiers; structure and marked-content
  alternative text. These are field findings with no fabricated visible bounds.
- Decode safe BOM-marked UTF-16/32 XML before rejecting DTD/entity declarations.
  Unmarked NUL-containing or malformed XML remains unsupported.
- Preserve independently found object matches and the input fingerprint when the
  native parser subsequently fails. Coverage remains failed and the exit is 2.
- Add optional local rendered-page OCR for supplied terms. Recognition findings
  use `PRIV-OCR-001`, type `review`, and page locations without invented bounds.
  Raw OCR text, terms and subprocess diagnostics are not serialized.
- Resolve tagged Widget OBJR references only when page membership, inherited
  field properties and object identity are verified. Unsupported links and
  ambiguous widget mappings are explicit unresolved outcomes rather than
  silently omitted blocks.

The resolver is now `tag-order-v5`; schema version remains 1. After reviewing the
baseline again, regenerate its approval:

```sh
pdfproof approve-baseline approved.pdf --out approved-v5.json --confirm-approved
pdfproof check candidate.pdf --checks accessibility --baseline approved.pdf \
  --baseline-approval approved-v5.json --out report.json --html report.html
```

## OCR limits and setup

Tesseract and Poppler (`pdftoppm`) must already be installed locally. English
language data (`eng`) is required. PDF Proof does not install or download them
during inspection. See the [Tesseract installation documentation](https://tesseract-ocr.github.io/tessdoc/Installation.html).
Pass explicit executable paths on any OS, including paths containing spaces:

```sh
pdfproof check candidate.pdf --checks privacy --terms private-terms.txt \
  --ocr /absolute/path/to/tesseract --ocr-renderer /absolute/path/to/pdftoppm \
  --out review.json --html review.html
```

OCR covers at most 25 rendered pages, with maximum dimension 2,400 pixels and an
8 MiB intermediate/output limit. The OCR stage shares a total time budget equal
to `--timeout`, separately from native inspection and optional veraPDF. No OCR
bounds or confidence values are asserted. A successful OCR stage remains partial:
recognition can miss content, cannot inspect covered pixels, and does not inspect
embedded payloads or earlier revisions. A failure preserves earlier native
findings. OCR cannot be combined with the narrowly declared native-text gate.

The local real integration used Tesseract 5.5.0 with English trained data,
Poppler pdftoppm 26.01.0, veraPDF 1.30.4 and Java 25. Tesseract's Ubuntu packages were
unpacked into a private tool directory without system installation; the wrapper
sets its library and language-data paths. Cross-platform OCR execution is not
claimed by this Linux run. Existing mocked tests remain portable.

## Remaining unsupported cases

Complex tag nesting, ambiguous/reassigned duplicate anchors, non-widget object
references, unsupported field values and general block-to-visual mapping remain
explicitly unresolved. Ordinary content edits can also move blocks, so the
conservative `content_or_order_changed` classification is retained. Painted-path
overlap remains a review observation, with limited clipping, blend and nested
form coverage. Contact discovery remains a native-text heuristic. Embedded
payloads and prior revisions remain outside initial scope. OCR is optional and
English-only in this implementation. Screen-reader/tab-order review and the
live customer pilot require human participation; W3C PDF3 is not satisfied merely
by successfully extracting a tagged sequence.


## Requirement coverage after these changes

| Requirement | Supported behavior and limit |
| --- | --- |
| F01 | File and batch scans preserve input hashes; malformed files and resource-limit cases remain explicit. |
| F02 | Native text, selected reachable fields (including static XFA packets) and optional rendered-page OCR; not every object representation or recoverable historical byte. |
| F03 | Selected later opaque path and image overlap observations; no general pixel-based proof of obscuration or removal. |
| F04 | Native-text email/phone discovery and masked counts; heuristic review items. |
| F05 | Selected object inventories distinguish presence from inspected fields; embedded payloads and prior revisions excluded. |
| F06 | Pinned real PDF/UA-1 machine validation; separate from human conformance review. |
| F07 | Selected nested tags, unique form streams, duplicate-reference assistance and verified widgets; unsupported or ambiguous mappings remain incomplete. |
| F08 | Required-stage reasons and a complete narrow native-text scope; full privacy/accessibility coverage remains partial. |
| F09 | Local offline JSON/HTML, masked term evidence and supplied-term path masking. |
| F10 | Independent checks and thresholds with 0/1/2 precedence; adding OCR never makes full coverage complete. |

Buyer interviews, live customer exports, screen-reader/keyboard review, and paid
pilot validation remain human tasks. Public-corpus execution does not complete
those tasks.


## Focused real-document observations

### XFA packet extraction

The installed source-lock entry
`PDF_UA-1/7.15 XFA/7.15-t01-fail-a.pdf` (SHA-256
`4cdf951278ccd783d94be0dfb36d3794946fdb271f3974dea696ac16c1128521`) was
checked with a synthetic absent-term control. The CLI parsed 267 static packet
strings and retained object-field coverage as partial with exit 2 because XFA
scripts and dynamic layout are not evaluated. No term was expected in this
public fixture; this verifies packet parsing and honest coverage, not leak recall
or completeness for arbitrary XFA.

| Input | Installed CLI observation |
| --- | --- |
| W3C Word two-column PDF | Self-comparison resolves 19 references; duplicate-reference review warning retained. |
| W3C interactive form PDF | Self-comparison resolves 33 references, including three verified widget references; review warning retained. |
| W3C OpenOffice two-column PDF | `ambiguous_replacement_text`; no order-comparison success claimed. |
| SampleWithFace.pdf | Parses and reports native contact review items; reading order remains `ambiguous_replacement_text`. No face detection is claimed. |
| TB3 h01 | All three planted term indices (1–3) observed; native matches plus three OCR review findings. The fourth supplied term is not planted in the upstream occurrence labels. |
| TB3 h06 | All four supplied term indices observed, including an OCR review finding. |
| TB3 h09 | All four supplied term indices observed; native matches plus three OCR review findings. |

These are additional focused invocations of the same installed wheel; they are
not added again to the 3,042-entry main audit totals. The W3C form was also
rendered for visual inspection. No screen-reader or tab-order review is implied.

## Verified results

The [sanitized aggregate results](public-corpus-results.json) record the
implementation commit, exact wheel fingerprints, counts and every filename/rule
discrepancy. Detailed local reports are in
`tests/public-corpus/final-report/index.html`, with JSON and HTML for each entry.

- **190 regression tests passed**, with real Tesseract and veraPDF enabled.
- **3,042/3,042 corpus invocations completed**. JSON, HTML, exit-policy consistency,
  supplied-term masking in reports/diagnostics and unchanged PDF hashes were
  checked for every invocation. All full-scope runs correctly returned 2.
- Two input-level limits were reported: one password-required local PDF and one
  public PDF exceeding the 1,000-page limit. Neither stopped the remaining batch.
- **207/207 expected combinations of term and document were observed** across
  the 60 source-labelled TB3 fixtures, including variants. This means at least
  one native or OCR observation for each planted term; it does **not** measure
  every occurrence, every hidden channel, or independent real-world accuracy.
  All 77 TB3 OCR stages finished within their limits and remained partial.
- Reading-order self-comparison resolved **484 entries**. Remaining outcomes were
  2,459 unresolved tag mappings, 25 ambiguous replacement-text mappings, 66
  unsupported object references, two repeated marked-content cases, four
  unsupported nested-content cases, and the two input limits. Many corpus PDFs
  are untagged/PDF-A test documents; these counts are not a reading-order accuracy
  rate. No human-approved order is inferred from self-comparison.
- **297/297 real PDF/UA-1 validator executions completed**, without execution or
  report-parser failures. Filename-derived rule expectations agreed in 285
  cases; 12 failed under different upstream rule IDs. One filename uses
  `7-18.3`; its clause is normalized to `7.18.3`, matching its directory.

| Filename-derived rule expected to fail | Actual failed rule | Cases |
| --- | --- | ---: |
| `7.1:5` | `7.1:6` | 1 |
| `7.18.7:1` | `7.11:1` | 4 |
| `7.2:3` | `7.2:39` | 1 |
| `7.2:3` | `7.2:16` | 1 |
| `7.2:19` | `7.2:40` | 2 |
| `7.2:27` | `7.2:28` | 2 |
| `7.2:41` | `7.2:42` | 1 |

These are fixture/profile discrepancies requiring interpretation, not a reason
to relabel the validator output. All 12 still produced machine failures. A direct
`verapdf --format xml --flavour ua1` invocation on `7.1-t05-fail-d.pdf` confirmed
rule `7.1:6`, with two failed checks; PDF Proof retained that same ID.

The full suite command was:

```sh
PDFPROOF_TESSERACT=/absolute/path/to/tesseract \
PDFPROOF_VERAPDF=/absolute/path/to/verapdf \
PDFPROOF_VERAPDF_CORPUS=/absolute/path/to/prepared-pass-fail-fixtures \
python -m pytest -q
```

### Clean wheel verification

The corpus's installed wheel contained five unused stale files left in the local
build directory by another branch. They were removed with a clean build. Every
one of the **21 retained package files** was verified byte-for-byte identical
between the corpus-tested wheel, clean wheel and current source. The wheel smoke
script now rejects stale or mismatched package files before installation.

The clean wheel was installed into another fresh environment. The synthetic
privacy and accessibility CLI demo passed, including native-text 0/1 outcomes,
full-scope 2 outcomes, masked reports, baseline approval and swapped-order
findings. Nine focused public cases were rerun successfully through that clean
installation, including real OCR and real veraPDF. The local report's
`wheel-verification.json` records both wheel hashes and the removed entries;
`environment.json` distinguishes the full-corpus wheel from the clean rebuild.
No wheel or release was published.
