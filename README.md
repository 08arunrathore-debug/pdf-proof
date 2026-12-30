# PDF Proof

PDF Proof is an early local PDF inspection preview described in [the build plan](PDF_Proof_Build_Plan.md). It provides a CLI with partial privacy and accessibility checks and offline reports. It is not yet a complete release checker: general reading-order comparison and other coverage remain incomplete; configurable policy thresholds are implemented.

## Run

Requires Python 3.11 or newer and pip. From the repository root on Linux or macOS:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m spike.fixtures
python -m pytest -q
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1` instead of the activation command above.

The fixture generator rewrites the synthetic PDFs in `fixtures/`. The [manifest](fixtures/manifest.json) labels the expected outcomes. The synthetic identifier is intentionally public test data, not a real secret. The tests verify that the covered identifier remains extractable and localized, that swapping tags changes the extracted sequence, and that the separate order-only pair renders identically. See the [phase 1 feasibility notes](docs/phase-one-feasibility.md) for the tested scope and unresolved structures.

## Findings and limits

- PDFium returns character bounds in PDF page coordinates for the simple, unrotated fixture. The rectangle is painted after the identifier; the test demonstrates extraction and a location within the rectangle, not general overlay detection or proof of visual coverage.
- The structure probe resolves direct page references and integer MCIDs containing simple `Tj` text. The two columns in the fixture use a simple flat structure. It resolves selected nested structure elements, named properties, text arrays, simple replacement text, tagged images and explicit form-stream references. Nested MCIDs and ambiguous replacement text remain unsupported; selected form content can inherit its parent MCID. It is not a complete parser and must not be used to claim accessibility coverage.
- Complex nested content references and additional extraction sources remain to be investigated. No PDF/UA conformance claim is made for these hand-built fixtures.
- Phase 0 buyer interviews and human review require participants and have not been performed. The [public-source buyer research](docs/phase-zero-desk-research.md) records a conditional product decision and the unverified pilot gate.

The coordinate spike in `spike/geometry.py` maps PDF user-space rectangles through a crop box and clockwise page rotation to normalized displayed coordinates. Tests compare all four rotations against actual PDFium-rendered pixels. This establishes the transform for simple page content; text extraction on more complex pages still needs integration and validation. Selected nested form XObjects are resolved using explicit stream references or inherited parent MCIDs; reused or ambiguous mappings remain unresolved.

## Shared engine preview

After installation, run `pdfproof check fixtures/ --checks privacy --out report.json` to inventory a file or a directory. Each PDF runs in a separate process with a 30-second default timeout, a 100 MiB file limit and a 1,000-page limit. `--timeout` accepts a finite value greater than zero and at most 86,400 seconds. The JSON includes a SHA-256 fingerprint, basic object presence and coverage for both modules. A malformed or password-protected PDF does not prevent subsequent files from being inventoried; password-protected inputs have a distinct failure reason. Each output is written via a temporary file and replaced atomically. JSON and HTML are written separately; if the second write fails, the JSON may already have been replaced and the command returns 2.

The default full-scope preview marks requested modules partial (or failed when inventory fails), and returns exit code 2. An explicitly selected native-text-only workflow can complete within its narrower scope, as described below. Unrequested modules are skipped. Inventory presence does not imply that object contents were inspected. Limits are provisional and not measured pilot defaults; process separation is not a security sandbox or a memory limit. Some PDF streams are decompressed before decoded-size checks, so an input can consume substantially more memory than its file size. Folder inspection is nonrecursive.

The privacy preview accepts `--terms terms.txt` with one case-sensitive exact term per UTF-8 line (up to 1 MiB and 1,000 distinct terms). It reports counts by page and term index without including term values. This checks native page text, document information strings, annotation contents, author, subject and supported rich text strings or XML streams, selected form values (including arrays and names), ActualText on reachable structure elements, catalog, page and invoked Form XObject XMP text and attributes, and marked-content ActualText in page streams and nested form XObjects. Other metadata streams, other annotation and form fields remain incomplete; optional OCR provides image-text review. Supplied terms are also checked in link URI actions, supported named GoTo/direct destinations, bookmark titles/actions, static JavaScript action strings/name-tree keys, and selected strings in URI, remote-GoTo, launch, submit-form, import-data and named actions. JavaScript and launch actions are never executed and remote documents are never opened; dynamic script values and un-followed external targets remain partial, with explicit coverage reasons. UTF-16/32 XML, document types and external entities are rejected; decoded metadata is limited to 8 MiB after decompression. Object traversal is bounded; an unresolved or over-limit object stage is marked failed while findings from independent source families and native text are retained where possible. An error within a family can still prevent later values in that family from being inspected. Failed inventory, contact discovery or overlay assessment stages are also reported without discarding independent findings. Privacy coverage therefore remains partial even if no match is found, and the exit status remains 2. Keep the terms file private and avoid putting sensitive values in input or output filenames.

Exact, case-sensitive matching is the default. `--match normalized` applies Unicode NFKC normalization, case folding, and collapses runs of Unicode whitespace to a single space (including trimming at both ends) before matching each supported source. Counts are non-overlapping occurrences in the normalized text. This can match text that differs from the supplied term; findings record the matching mode. For normalized page matches, source spans and bounding boxes are provided only when character indexing can be verified and the page has at most 1,000,000 extracted characters. Normalization across unsupported Unicode character boundaries fails closed. Spans can be overinclusive; unavailable locations are null.

Privacy checks also discover recognizable email and phone patterns in native page text, even without a terms file. These are informational review items, not automatic privacy-policy blocks. Reports include page, count, pattern type, and a document-local occurrence group for repeated values; they do not include the values themselves. Matching is heuristic and does not cover every phone or email format, image text, or non-page fields. A 10,000-match per-document limit fails inspection if exceeded.

Pass `--html report.html` alongside `--out report.json` for a self-contained offline HTML view of the same findings and coverage. Each file is replaced atomically, but the two replacements are not a transaction: an error writing the second file can leave the first updated. Reports use anonymous `Document N` labels by default and omit local input paths. Add `--include-input-paths` only when a report must preserve local paths; supplied terms are still masked from those paths. Screenshots and external resources are not included.

The inventory counts page link annotations, embedded-file references, and PDFium page-object types (text, images, forms, paths, shading and other objects). Per-page counts record object presence only; they do not inspect object contents. Counts are lower bounds when `counts_complete` is false. A populated form at the traversal depth limit marks the inventory partial and its image-only result unknown, including in accessibility-only checks; JSON and HTML show the status and reason. It flags an image-only candidate when an image object is present and no native page text is extracted. This is not a scan classification: images can be illustrations, invisible or clipped, and text extraction can miss a hidden text layer. Counts of file references are by source, so one file referenced in several places can be counted more than once. Full-scope known-term checks also inspect name-tree keys and selected file-specification filenames and descriptions; embedded payloads remain uninspected. Pages with no extractable native text are listed in JSON and HTML. In full-scope privacy checks, pages containing images are also flagged when native text is present; this marks native-text coverage partial because image content remains uninspected. If page-object inspection fails, the page is marked unresolved while extracted text findings are retained. Optional local OCR is available as described below; it remains review-only and incomplete.

The accessibility preview reports a missing or empty document language and the absence of a structure-tree entry as document-level review findings. Presence alone does not establish that a language value or tag tree is valid. These are PDF Proof's own preliminary checks, not veraPDF rule results or PDF/UA validation; general reading-order comparison and accessibility coverage remain incomplete.

For exact native page-text matches, findings may include `bounds`: one normalized bounding box per occurrence in displayed page coordinates (top-left origin), when the glyph bounds are fully within the page and mapping checks succeed. Bounds are null if location extraction fails, cannot be verified, disagrees with the match count, or exceeds 100 occurrences on a page. These rectangles describe glyph geometry; they do not prove final visibility, or that an overlay exists or obscures the text. Explicitly clipped, invisible, off-page and unresolved form text is reported without bounds.

## Build and installation checks

To build a wheel, run `python -m pip install build` and `python -m build --wheel`. `python scripts/smoke_wheel.py` installs the wheel into a fresh temporary environment and exercises the installed command and both report formats. The CI workflow runs the test suite and this smoke check on Linux, Windows, and macOS with Python 3.11 and 3.13. Dependency downloads are needed for installation; running the checks themselves does not require a network connection. Full-scope checks return exit code 2 even when a report is produced. The explicitly scoped native-text workflow below can provide a passing CI gate within its supported scope.

For Phase 4 verified behavior and the pending human agreement gate, see the [accessibility verification procedure](docs/phase-four-accessibility.md).

For a supervised local evaluation, see the [private pilot runbook](docs/private-pilot.md). The pilot workflow remains a preview; its experimental baseline comparison does not cover general PDFs or full accessibility checks.

For an experimental reading-order comparison, provide an already reviewer-approved PDF with `--checks accessibility --baseline approved.pdf`. To explicitly record approval, run `pdfproof approve-baseline approved.pdf --out approved.json --confirm-approved` after human review, then include `--baseline-approval approved.json` with the check. The approval stores a fingerprint and resolver version, not document text; a changed baseline reports a mismatch. Supplying a PDF without an approval remains an experimental comparison. Nested structure elements, selected page and explicitly referenced form-stream MCIDs with `Tj` or `TJ` text, simple replacement text and tagged image objects are supported; reused tagged forms, nested MCIDs and ambiguous combinations remain unsupported. Image anchors use hashes of raw stream bytes in memory; no image bytes or anchors are written to reports. Changed text or order generates a review item with page/MCID references and no paragraph text. An unsupported structure or unreadable baseline reports an explicit unresolved or unavailable reason; it does not mean the order is unchanged. Duplicate blocks require uniquely matching page, MCID and stream references and a review warning; changes to those references remain unresolved. Full reading-order mapping is still incomplete, and exit code remains 2.


Optional machine validation: install veraPDF **1.30.4** separately, then supply `--checks accessibility --verapdf /path/to/verapdf` (on Windows, supply the installed executable or launcher path). PDF Proof requests its PDF/UA-1 profile and retains rule identifiers and failed-check counts, without copying validator descriptions or document content. A missing validator, timeout, wrong version, malformed output, or unexpected profile is reported as a failed validator stage. Overall accessibility coverage remains partial: machine checks do not replace human review or complete reading-order mapping, and the CLI continues to exit 2. The default timeout applies separately to the inventory worker and validator. veraPDF is a separately installed dependency with its own license; consult [veraPDF documentation](https://docs.verapdf.org/).


`--fail-on` sets the severity threshold for confirmed matches and veraPDF findings; review items remain for human decision. Results include per-stage coverage and a policy outcome. Incomplete required coverage takes precedence over blocking findings (exit 2); completed checks return 1 for blocking findings or 0 otherwise. Full-scope modules remain partial and return 2. The native-text-only workflow below can return 0 or 1 within its stated scope. If `--include-input-paths` is selected, supplied terms in paths are redacted using the selected matching mode; if a supplied term would still occur verbatim in either serialized report, both reports are withheld and the command returns 2.

A bounded overlay review observes opaque filled paths and later image objects
painted after located term matches, including selected transformed nested forms.
Four local render states measure suppression of overlapping text glyph pixels;
transparent or non-contributing images and clipped or non-contributing paths do
not produce findings. Reports include pixel counts/fraction, not screenshots or
text. Object activation changes only in memory and is restored without saving
the PDF. Resolution, candidate and traversal limits apply; patterns, complex
transparency and arbitrary blend interactions remain incomplete. An overlay
observation is a review item, separate from the confirmed supplied-term finding. See the
[current coverage matrix](docs/pilot-coverage-completion.md).

## Scoped native-text release gate

For a narrow check of supplied terms in native page text, run:

```sh
pdfproof check release.pdf --checks privacy --scope native-text --terms private-terms.txt --out report.json --html report.html
```

Exit 0 means no blocking match and completed coverage **only for native page text**; exit 1 means a blocking match with completed scoped coverage; exit 2 means a required stage failed or was incomplete, even if a blocking match was also found. This scope does not inspect metadata, form fields, annotations, ActualText, OCR, or accessibility. Image-bearing pages, nested forms, pages with unresolved native-text object mappings, and pages with no extracted native text are incomplete. It must not be treated as proof that all sensitive content is gone. The default `full` scope remains incomplete. A CI step may run the command above and use its exit status, provided the team has accepted this restricted scope.

| Coverage | Native-text scope | Default full scope |
|---|---|---|
| Native page text / supplied terms | Required | Inspected |
| Metadata, annotations, forms and replacement text | Skipped | Selected fields inspected; partial |
| Image content / OCR | Not inspected; image-bearing pages incomplete | Optional OCR; partial |
| Reading order / veraPDF | Not requested | Optional; partial |
| Embedded payloads / prior revisions | Outside scope | Outside scope |

See [veraPDF corpus validation](docs/verapdf-corpus-validation.md) for pinned fixture provenance and real runner results.

A [sanitized sample JSON report](docs/sample-native-text.json) and [offline HTML report](docs/sample-native-text.html) show a successful native-text-only run on the synthetic approved fixture. They are examples of the restricted scope, not evidence that a real document is free of sensitive content.

Example GitHub Actions job for the narrow native-text gate, assuming `release.pdf` and a privately provisioned `private-terms.txt` already exist in the job workspace:

```yaml
jobs:
  scoped-pdf-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: '3.11'
      - run: python -m pip install .
      # Build release.pdf and provision private-terms.txt securely before this step.
      - run: pdfproof check release.pdf --checks privacy --scope native-text --terms private-terms.txt --out report.json --html report.html
```

Provisioning and protecting the terms file is the CI owner's responsibility. Do not upload the terms file or unreviewed reports as public artifacts. This job does not check the excluded sources listed above.

The `real-verapdf` CI job downloads and checksum-verifies veraPDF 1.30.4 and the public corpus pass/fail fixtures before running the real validator test on Linux, Windows and macOS. It requires Java and network access during CI setup; PDF Proof does not download the validator during a scan. See the [corpus evidence](docs/verapdf-corpus-validation.md) for provenance and local results.


Reading-order resolver `tag-order-v7` replaces earlier versions. After human review, reapprove each baseline with `pdfproof approve-baseline approved.pdf --out approved-v7.json --confirm-approved` and pass that manifest with `--baseline-approval approved-v7.json`; older manifests are rejected. Duplicate anchors are compared using page, MCID and (for form content) stream references only when those references match uniquely; a review finding warns that exporters can reassign them. Unrelated unique blocks can be edited while the duplicates retain matching references. Renumbered or otherwise ambiguous duplicates remain unresolved.

## Engineering case study

For a higher-level explanation of the inspection scope, evidence and release limitations, see the [PDF Proof case study](https://arunrathore.arunlabs.co.in/projects/pdf-proof/). For the distinction between visual masking and permanent redaction, see [How to redact a PDF permanently and verify it](https://arunrathore.arunlabs.co.in/blog/how-to-redact-a-pdf-permanently/). The repository's tests and implementation status remain the authority for supported checks.


## Public corpus audit and optional OCR

The [public corpus audit](docs/public-corpus-audit.md) describes the source-locked
3,033 public PDFs, existing local test files, known-term versus robustness tests,
real validator checks, and unsupported cases. Downloads and detailed reports
stay in the ignored `tests/public-corpus/` directory.

Optional local rendered-page review requires Tesseract and the selected local language models.
PDFium renders pages in an isolated process by default; Poppler is an optional override:

```sh
pdfproof check candidate.pdf --checks privacy --terms private-terms.txt --ocr /absolute/path/to/tesseract --out review.json --html review.html
```

OCR findings are review items; recognition can miss or misread content. It stays
partial, covers at most 25 pages at a maximum dimension of 2,400 pixels, and has
its own total time budget equal to `--timeout`. Full-scope exit status remains 2.
Use explicit executable paths on Windows, macOS or Linux; real OCR integration is verified on Linux, Windows and Intel macOS
with English/Hindi synthetic fixtures; see the [OS evidence](docs/pilot-os-ocr-results.json). OCR is not part of the native-text-only gate.

The current reading-order resolver verifies selected tagged widget references;
unsupported object references and ambiguous field/page mappings are reported.
After human re-review, recreate old baseline approvals for `tag-order-v7`.


## Local browser interface

After installation, run `pdfproof-web` (or `python -m pdfproof.web`). It prints a
localhost URL on an available port. Open it to select a PDF, choose privacy,
accessibility or both, optionally supply terms and a baseline/approval manifest,
and run the checker. Open the HTML report in a new tab or download HTML/JSON.
The interface is included in the wheel and works without the repository checkout.
`python scripts/demo.py` remains an equivalent repository shortcut.

Use `--port 41309` to choose a port explicitly. To enable pinned PDF/UA-1 machine
validation, add `--verapdf /path/to/verapdf` (version 1.30.4). Without it, the UI
clearly reports machine validation as unavailable. Baseline upload alone is an
experimental comparison; it does not approve a baseline. Supply an existing v7
approval manifest created by the CLI after human review to verify approval/hash.

Each PDF is limited to 20 MiB in the browser interface. Requests run one at a time,
with the CLI's limits and an outer 100-second timeout. Native-text scope requires
privacy only and supplied terms; full-scope coverage still returns exit 2. The UI
shows this separately from the finding count. Unsupported/malformed PDFs produce
incomplete reports, not passes. Terms may cause a report to be withheld when it
cannot be serialized safely.

The server binds only to `127.0.0.1`, checks the local origin and a session token,
and serves only UI assets, synthetic examples and generated reports. Uploaded
filenames are ignored. Input copies and terms are held in private temporary files
and deleted after each check. Reports remain in temporary storage until shutdown;
restart clears them (at most 50 reports per session). Stop with Ctrl+C for cleanup;
abrupt process termination may leave OS temporary files. No cloud upload is used.
The scanner is not a security sandbox for hostile PDFs.

The responsive UI includes keyboard navigation, a skip link, visible focus,
native disclosure, labeled inputs, progress/error announcements and explicit
new-tab link names. Human accessibility and unfamiliar-developer validation remain
pilot tasks; automated browser checks do not establish conformance.

See the [Phase 5 installation and integration handoff](docs/phase-five-integration.md)
for activation-free Windows/Linux wheel commands, dependency inventory, recorded
cross-platform evidence, report-reference checks and the remaining human acceptance gate.

For repeatable synthetic timing, per-rule labels, dependency-notice evidence and
blank human acceptance forms, see the [hardening evidence](docs/hardening-evidence.md)
and [pilot acceptance record](docs/pilot-acceptance.md). These do not claim a
completed customer pilot or authorize a release.

### Accuracy-oriented local OCR

Use `--ocr-data /path/to/tessdata_best --ocr-languages eng+hin` with the local
Tesseract executable. Explicit model setup, Windows/macOS/Linux installation,
browser configuration, and the reviewed PDF/UA rule discrepancies are documented
in [the validator and OCR review](docs/validator-and-ocr-review.md).

### Machine-only accessibility gate

`pdfproof check candidate.pdf --checks accessibility --scope pdfua-machine --verapdf /path/to/verapdf --out ua.json --html ua.html`
returns 0 for completed clear machine checks, 1 for blocking machine findings,
and 2 when the required stage fails or the input cannot be inspected. This scope
excludes reading-order regression and human accessibility review; it is not a
PDF/UA conformance certificate. The same scope is available in the configured UI.
See [current coverage and verification](docs/pilot-coverage-completion.md).

### Explicit inspection profiles (schema 0.3)

Use `--profile` to select a versioned set of mandatory checks. The complete
[profile matrix](PDF_PROOF_COVERAGE_MATRIX.md) lists scope and exclusions.
Legacy `--scope` commands use schema 0.2. Both report shapes use anonymous
document labels by default; `--include-input-paths` opts into local paths.

```sh
pdfproof check candidate.pdf --profile native-text --terms terms.txt --out native.json --html native.html
pdfproof check candidate.pdf --profile standard-privacy --terms terms.txt --out standard.json --html standard.html
pdfproof check candidate.pdf --profile pdfua-machine --verapdf /path/to/verapdf --out ua.json --html ua.html
```

Standard privacy can complete only for strictly supported native-text pages and
a successfully observed traversal of the selected reachable string-field scope.
It excludes embedded payloads, prior revisions and unselected representations.
The percentage is completed mandatory stages divided by mandatory stages, not
detection accuracy or a document-safety percentage. Incomplete coverage returns
2 even when a confirmed blocking finding is retained.

Selected-field privacy coverage now includes supported native annotation
appearances, including inactive widget states, and mixed-content XMP. Findings
identify stored content and original containers; they do not certify what is
visible. Optional layers, unsupported appearance content and unverified
bidirectional mappings remain incomplete. See the
[Phase 3 coverage and reproducible fixtures](docs/phase-three-content-coverage.md).

Optional `--ocr-orientations quarter-turns` checks rendered pages at four
orientations within the same OCR deadline. Candidate counts are not added
together. OCR remains review-only and incomplete. See the
[measured OCR quality and limitations](docs/phase-five-ocr-quality.md).

### Local batch review (Phase 9)

The browser UI accepts up to 20 PDFs per batch (20 MiB each) and runs one local
check at a time. Choose one of the seven inspection profiles or select **Custom**
to set modules and scope. Each file receives an independent outcome and
sanitized HTML/JSON report; unreadable documents do not stop the batch. You can
filter outcomes, retry failed/cancelled files and cancel the active check plus
remaining work. Cancellation removes private temporary data and does not turn
an incomplete check into a pass. Reports stay local until the server stops.

Sensitive terms are cleared after each batch. Re-enter them before retrying.
Only OCR languages configured when starting the server can be selected. Progress
is per document, not per page. Page previews and clickable PDF coordinates are
not implemented. Automated Chromium coverage exercises desktop and mobile
workflows but does not replace screen-reader or human acceptance review. See the
[Phase 9 workflow record](docs/phase-nine-frontend-workflow.md).


### Performance and cancellation evidence

The optional `benchmark` extra enables reproducible synthetic workloads that
records wall time, inspection-stage timing, sampled process-tree RSS and
temporary storage. The benchmark includes page-count, table, nested tagged,
image, OCR (when configured) and failure-isolated batch cases. Samples are
lower bounds, not customer capacity claims. See the
[Phase 10 performance and reliability record](docs/phase-ten-performance-reliability.md)
and [historical aggregate measurements](docs/verification/phase-ten-resource-benchmark.json)
and [integrated qualification measurements](docs/verification/phase-ten-integrated-resource-benchmark.json).

### Diagnose a local installation

Run `pdfproof doctor` after installing the wheel to check the Python runtime and
core PDF libraries. Add explicit local paths to verify optional tools and models:

```sh
pdfproof doctor --verapdf /path/to/verapdf \
  --ocr /path/to/tesseract --ocr-data /path/to/tessdata_best \
  --ocr-languages eng+hin
pdfproof doctor --json
```

The command makes no network requests and opens no PDFs. It reports only tool
versions and language names; it does not print supplied executable or model paths.
Model availability means the requested local files exist and are nonempty,
not that OCR inference has been validated. Core versions are installed
distribution metadata, not native import tests.
Missing optional tools remain informational unless a path was explicitly
requested. A configured but unavailable or incompatible tool returns exit 1.
See the [Phase 11 packaging handoff](docs/phase-eleven-packaging-handoff.md).

For the short operator checklist and supervised synthetic exercise, see the
[pilot handoff](docs/pilot-handoff.md). Human acceptance and customer validation
remain explicitly unverified.
