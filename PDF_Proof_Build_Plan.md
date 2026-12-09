# PDF Proof — Product requirements and implementation plan

**Product decision.** Build a read-only, local PDF checker for teams that publish documents from recurring templates. Give the release engineer two independent commands within one application: verify that specified sensitive values disappeared, and check that assistive technology can still follow the document’s intended structure. Both checks produce one reviewable release report.

**Planning assumptions.** One full-time Python engineer, existing laptop, zero paid infrastructure, English-language digitally generated PDFs first. Target a working demonstration by week 4 and a pilot-ready release in weeks 6–8. Re-estimate after the tag-to-page mapping spike. These are engineering estimates, not measured throughput or commitments.

## 1. First customer and release workflow

Start with a small document-generation agency that publishes recurring public reports with selected client details withheld. Interview the developer who owns the template and the person who signs off the release. Establish whether the same organization already reviews privacy and accessibility on the same output.

1. The reviewer approves the intended reading order of a representative template and saves a local baseline.
2. The build produces a candidate PDF. The publisher optionally supplies a private list of strings that must disappear.
3. PDF Proof runs privacy, accessibility, or both. It records the file fingerprint, selected checks, coverage, findings, and engine versions.
4. A reviewer sees the affected page and the reason for each finding. They fix the document in the source authoring system and export again.
5. CI compares the next export against the same baseline. A reviewer explicitly approves a new baseline when the template intentionally changes.

## 2. Functional requirements

| ID | Required behavior | Acceptance condition |
|---|---|---|
| F01 | Inspect one file or a folder without modifying inputs. | Original hashes match before and after a run. One unreadable file cannot cancel the remaining batch. |
| F02 | Find user-specified terms in page text, replacement text, metadata, comments and form values. Support exact and documented normalized matching. | A synthetic identifier present only in ActualText is located and reported with its source field. |
| F03 | Flag potential redaction overlays. Combine text bounds, overlap, paint order and visible coverage where supported. | A matching forbidden term beneath a painted rectangle produces a confirmed term finding. The rectangle alone produces at most a review item. |
| F04 | Discover recognizable email and phone patterns; identify repeated occurrences across pages. | Show the number and location of matches. A public contact address alone does not fail a privacy policy. |
| F05 | Inventory attachments, bookmarks, links, scans and unsupported representations. | Distinguish inspected fields from objects merely detected. Embedded-file contents and prior incremental revisions are outside initial inspection coverage. |
| F06 | Run a pinned veraPDF PDF/UA-1 profile and retain upstream rule identifiers. | A missing document language produces a traceable structural finding with document-level location. |
| F07 | Present the tagged reading sequence on supported pages and compare against an approved baseline. | Swapping two tagged paragraphs produces a localized change even when the rendered pages are identical. |
| F08 | Mark ambiguous layouts and partial results for review. | An image-only page with OCR disabled and a page with unresolved tag mappings each have a specific coverage reason. |
| F09 | Produce offline HTML and versioned JSON, with masked values. | Both outputs agree on counts, severity, coverage, and file status. Neither includes supplied terms in clear text. |
| F10 | Permit independent module selection and policy thresholds. | A privacy-only run identifies accessibility as unrequested and makes no accessibility claim. |

The pilot inspects exported documents. Editing, automatic remediation, exhaustive forensic recovery, full screen-reader simulation, and certification fall outside its scope. Reading order can be legitimately ambiguous. A difference from an approved template proves that the order changed; the reviewer decides whether the change is a defect.

## 3. Architecture and technology

Build one installable Python package. The CLI orchestrates a bounded worker process for each PDF. Each worker inventories document objects and loads pages on demand. Privacy and accessibility analyzers consume the same page identifiers and coordinate transforms. The parent aggregates normalized results even when one worker exits unexpectedly.

| Layer | Proposed stack | Implementation responsibility |
|---|---|---|
| Interface | Python, Typer | Validate paths and options, choose modules, load policy, dispatch files, return batch exit code. |
| Structure | pikepdf | Traverse reachable PDF objects, metadata, annotations, forms and tagged structure. Guard traversal against cycles and excessive nesting. |
| Page rendering and text | pypdfium2 / PDFium | Return text positions and optional page crops. Normalize origin, crop box, scale and rotation before comparing coordinates. |
| Privacy | Python Unicode normalization, regex, term matching and geometry | Preserve original character offsets when normalization changes length. Keep confirmed term matches separate from inferred intent. |
| Accessibility | veraPDF CLI, Python structure traversal and sequence alignment | Run selected machine checks. Resolve page and marked-content references to text blocks. Match stable headings and paragraph anchors across exports. |
| Results | Pydantic, Jinja2 | Validate JSON records and escape all document-derived HTML. Produce a static report without external scripts or fonts. |
| Testing and delivery | pytest, synthetic PDF fixtures, wheel, GitHub Actions | Run identical checks on Windows and Linux. Pin tested versions, record licenses and dependency installation requirements. |
| Optional extension | Tesseract with local language data | Inspect visible text in raster pages. Record OCR language, confidence and page coverage separately from native text extraction. |

**Resource design.** Process pages lazily and cap file size, page count, render resolution, worker concurrency and elapsed time. Derive shipping defaults from measured pilot files. Run the validator with explicit arguments and a timeout. Use per-job temporary directories and remove intermediates on success or error. Treat subprocess separation as crash containment; use an OS sandbox or restricted container when isolation from untrusted inputs is required.

**Cost model.** Core checks run on the customer’s CPU without a model API, account, server or database. Downloads for installation happen before offline use. The builder supplies code and fixtures; customers supply compute and local storage. Track peak memory and wall time before promising batch capacity.

## 4. Contracts and decision rules

Example proposed CLI:

```bash
pdfproof check release/ --checks privacy,accessibility --terms private-terms.txt --baseline approved/ --out qa/
```

A finding carries the document ID, module, stable rule ID, result type, severity, evidence source, page and normalized bounding box when available, masked description and suggested reviewer action. Keep document-level findings valid without page coordinates. A separate coverage record identifies each requested check as completed, partial, skipped or failed, including its reason.

| Example | Output | Default action |
|---|---|---|
| A forbidden identifier remains in a form field | Confirmed match with field location | Block release under the known-term policy |
| Tag order differs from approved order | Before/after block identifiers and page locations | Request human review |
| Expected baseline is missing or incompatible | Baseline comparison incomplete | Require review before accepting a replacement |
| A PDF/UA rule fails | Machine finding with validator profile and rule ID | Apply configured severity threshold |
| A parser times out | Incomplete inspection with failed stage | Fail a strict CI run and continue the folder |

Proposed exit codes: **0** for completed checks without blocking findings, **1** for completed checks with blocking findings, **2** for required checks that could not complete. For a mixed batch, 2 takes precedence and the JSON retains all findings. Save reports atomically to avoid presenting a truncated report as complete. Avoid raw terms in command arguments, logs, exceptions, baseline files and reports. Page screenshots are opt-in because even unrelated visible text may be sensitive.

## 5. Build phases and tasks

| Phase | Tasks in implementation order | Deliverable and exit gate |
|---|---|---|
| 0 · Buyer validation, days 1–2 | Interview five teams about their last rejected PDF, frequency of exports, review time and budget owner. Show a manually prepared sample report. Ask them to run a local pilot with synthetic or approved examples. | Record which teams need both modules. Target two pilot participants before investing in packaging. |
| 1 · Fixtures and feasibility, days 3–5 | Create paired good/bad exports. Assign rule IDs and expected outcomes. Spike coordinate conversion on rotated pages and resolve two tagged columns into ordered text. Try a file with nested content references. | A labeled fixture manifest, one localized privacy defect and one reading-order defect. Record unsupported structures explicitly. |
| 2 · Shared engine, week 2 | Implement CLI, input hashing, document inventory, page transforms, lazy rendering, worker limits and coverage records. Add single-file and batch outputs. | Correct evidence location on cropped and rotated pages. A malformed file cannot stop the next file. |
| 3 · Privacy, week 3 | Implement known-term matching by extraction source, normalized offsets, email/phone discovery and simple overlay detection. Add masking and report-leak tests. | All seeded in-scope leaks are found. Clean controls remain clear of confirmed leaks. Raw test identifiers never appear in exported evidence by default. |
| 4 · Accessibility, week 4 | Integrate veraPDF and parse its output. Traverse tags, map supported content to blocks, align against an approved export and display uncertain matches. | Two visually identical PDFs with different tag order generate a specific regression. Human review agrees on the synthetic example. Both modules can now be demonstrated. |
| 5 · Usability and integration, week 5 | Complete HTML and JSON, configure CI thresholds, implement baseline approval, document dependencies and test installation on fresh Windows and Linux environments. | An unfamiliar developer can install the tool, reproduce the demo and block a defective export without editing Python. |
| 6 · Private pilot, week 6 | Have reviewers run two consecutive releases on their machines. Collect opt-in aggregate counts, reviewer decisions, review time, install failures and runtime. Ask which check they would pay to keep. | Target repeat use by one team and one paid-pilot commitment. Record objections separately from technical defects. |
| 7 · Hardening and launch, weeks 7–8 | Fix recurring pilot issues, rerun fixtures, pin versions, document coverage and license obligations, publish a versioned package and sample reports, and provide baseline upgrade instructions. | A clean install reproduces the reference report. A pilot user completes the full export–check–fix–rerun workflow independently. |

Phase 4 engineering verification and supported mappings are recorded in the
[accessibility verification procedure](docs/phase-four-accessibility.md). The human
screen-reader agreement gate is pending; automated comparison alone does not close it.

Phase 5 now includes an installed local browser workflow: select PDF, choose
modules, terms, baseline/approval and policy, run, and open/download reports.
The [pilot runbook](docs/private-pilot.md) describes it, and the
[Phase 5 handoff](docs/phase-five-integration.md) records installation evidence
and dependency requirements. Fresh-wheel automation
verifies the workflow; independent unfamiliar-developer acceptance remains a
human gate, alongside the Phase 4 screen-reader review and Phase 6 live pilot.

Pilot and launch preparation now includes a blank
[human acceptance record](docs/pilot-acceptance.md), a reproducible synthetic
benchmark and runtime-notice inventory in the
[hardening evidence](docs/hardening-evidence.md). These do not satisfy human
review, customer validation or release authorization gates.

## 6. Verification checklist

- **Privacy controls:** true removal versus a drawn rectangle, searchable hidden text, a term split across text runs, repeated terms, ActualText-only leakage, a form field, and a deliberate public email address.
- **Accessibility controls:** missing tags, missing language, identical visuals with swapped tag order, a legitimate content revision, a two-column page with a sidebar, and an unchanged baseline.
- **Coverage controls:** encrypted, malformed, rotated, cropped, image-only, embedded-file and oversized examples. Assert specific incomplete reasons.
- **Report controls:** inspect JSON, HTML, logs and temporary output for synthetic secret strings. Test HTML escaping with document text containing markup.
- **Release measurements:** record detection against labeled fixtures per rule, reviewer-confirmed precision on pilot findings, false blocks per export, incomplete pages by reason, and median/p95 runtime on documented hardware. Keep corpus size alongside every rate.
- **Accessibility review:** have a reviewer compare the reading sequence against a screen reader on representative files. Capture disagreements as fixtures with intended order and rationale.

## 7. First milestone and expansion decisions

The first demonstration requires three files: an approved tagged report, a candidate with a covered but recoverable synthetic ID and swapped paragraph order, and a corrected candidate. Run both modules on the defective candidate, locate both issues in one report, then rerun on the correction. This exercises the full user workflow before a desktop UI is needed.

After pilot review, prioritize OCR if scans account for substantial missing coverage, complex table mapping if it drives repeated manual review, or desktop packaging if CLI installation prevents adoption. If buyers consistently purchase only one module, keep the shared engine and package the two checks independently. Revisit pricing after observing repeat use and the time saved per release.

## Technical references

- [pikepdf documentation](https://pikepdf.readthedocs.io/en/latest/)
- [pypdfium2 API, installation and licensing](https://pypdfium2.readthedocs.io/en/stable/)
- [veraPDF validation profiles and machine-verifiable PDF/UA checks](https://docs.verapdf.org/validation/)
