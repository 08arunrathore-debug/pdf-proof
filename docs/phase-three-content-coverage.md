# Phase 3 — selected PDF content coverage

Original base: main `4b3e9cb`. Phase 2 was independently reviewed in
[PR #55](https://github.com/08arunrathore-debug/pdf-proof/pull/55) and merged
at `d03d256` after all ten integrated CI jobs passed. The prepared Phase 3
integration incorporates that exact validator tree and the previously merged
Phase 9 workflow. Pre-integration evidence below remains historical; this
candidate passed 391 local tests with five optional integration skips and a
fresh installed-wheel smoke. Hosted integrated checks are still required.
Merge and verify the remaining phases in dependency order. This change preserves all seven profiles, read-only input
handling, local execution, masking and independent module selection.

## Implemented extension

The selected-field contract is now `selected_reachable_string_fields_v5`.
The original selected-field families and subsequent annotation appearance,
optional content, JavaScript, external action, and XFA families are observed
separately.

| Representation | Inspection and evidence |
| --- | --- |
| Native annotation appearance text | Read a bounded detached in-memory copy with PDFium; report original page and appearance-container object reference, never detached object IDs or visible bounds |
| Normal, rollover, down and named appearance states | Inspect all stored streams, including inactive widget states; do not expose state names or claim each state is displayed |
| Split operators/TJ and nested appearance Forms | Decode through PDFium with inherited Form resources, depth/operator guards and source-specific findings |
| Invisible, clipped and off-page appearance text | Find stored native text without a fabricated visible rectangle |
| Appearance ActualText, Alt and XMP | Inspect separately from decoded glyph text; malformed metadata retains independently found native matches |
| Mixed-content XMP | Inspect a value split by nested XML formatting; do not join independent RDF siblings merely because they share a parent |
| Bookmark destinations | Inspect selected GoTo/Dest strings in addition to titles and URI values |
| Inherited page resources | Resolve bounded Parent chains without inserting new dictionaries into the PDF |
| Associated-file references | Add annotation AF, structure AF, reachable XObject AF and appearance AF; filenames/descriptions may be inspected, EF payloads remain uninspected |
| Optional-content declarations and marked-content properties | Inspect selected names and record metadata presence; actual layer content remains unsupported and cannot yield a completed standard-privacy check |
| Bidirectional native text | Retain confirmed matches but mark mapping unverified/incomplete and withhold uncertain term bounds |
| Image, Type3, pattern, soft-mask or unsupported XObject appearance content | Keep observed native findings while reporting the missing representation; never silently turn omitted content into a clear result |

The other existing families still inspect their declared selected fields:
document information, attachment metadata, annotation fields/rich text, links,
bookmarks, document/page/invoked-Form XMP, page marked content, form values,
form metadata, structure ActualText and structure Alt. No arbitrary dictionary
key, unreferenced object, embedded payload or prior revision is promoted into
scope. Unicode exact/normalized matching remains explicit.

## Scope and schema compatibility

The mandatory stages and names of the seven profiles are unchanged. Profile
schema 0.3 retains its contract structure; the field extractor's explicitly named
scope is v4. Clients must not assume an exact family count.
New representation records separate presence, metadata inspected, native content
inspected, completed/partial/unsupported/failed status, reason and original
container reference. Reference and representation reporting caps are explicit;
truncated evidence does not stop traversal or remove an incomplete outcome.

A native appearance may be inspectable even though its original annotation is
clipped, invisible or inactive. Its term match is evidence of stored content,
not final visual appearance. Multiple state references can produce multiple
finding records for the same underlying stream; record counts are not unique
leak counts or per-occurrence accuracy. The offline HTML now labels stored-field
findings correctly and exposes their original container references.

The standard profile still returns 0 only within its declared supported scope,
1 for a blocking match after complete scoped inspection, and 2 for incomplete
or failed required stages. Findings survive incomplete coverage. Optional layers,
unverified bidirectional mapping, unsupported appearance representations and
resource limits remain 2. Native-only and accessibility-only requests retain
their own requirements; unrequested modules do not gate them.

Legacy report schema is now 0.2 and profile schema is 0.3. The document `file`
value is an anonymous `Document N` label by default. `--include-input-paths`
explicitly restores the previous path behavior and retains supplied-term masking.
The published native-text JSON/HTML reference reflects the new label and schema.
Additional findings/sources may appear where content was previously missed.
Older baseline approval manifests are unaffected: the tagged-order resolver is
unchanged by this phase.

## Bounds and failure isolation

- Existing document worker deadline, file/page limits and 10,000-node selected
  traversal remain active.
- At most 64 appearance streams per document; overflow is `appearance_count_limit`.
- At most 16 MiB serialized detached appearance and one million extracted
  characters per appearance. This is not a process-level peak-memory guarantee.
- Appearance content has an eight-level Form guard and 10,000-operator guard.
- XML is limited to 8 MiB, 10,000 elements and 64 nesting levels; declarations and
  entities remain rejected after safe decoding.
- Appearance count, traversal, serialization and text limits have distinct safe
  reason codes. Arbitrary parser exception text is never serialized.
- A malformed appearance does not suppress the next independent appearance;
  malformed appearance XMP does not suppress its native term finding.

No JavaScript/form action is invoked. Only text/object APIs are used for detached
inspection. Embedded payloads are not interpreted, validated or executed.
Some native-library allocations/stream decoding precede size checks, as in the
existing parser; these guards are not an OS security sandbox or hard memory cap.

## Authored ground truth and reproduction

The [fixture manifest](../fixtures/content-cases/manifest.json) records hashes,
provenance, selected source, expected term presence and expected profile exit.
Its identifier is deliberately public synthetic test data. It is not included
in generated JSON/HTML reports.

```sh
python -m spike.content_fixtures
python -c "from pathlib import Path; Path('synthetic-terms.txt').write_text('SYNTHETIC-AP-7924', encoding='utf-8')"
pdfproof check fixtures/content-cases/ --profile standard-privacy \
  --terms synthetic-terms.txt --out content.json --html content.html
```

The mixed batch intentionally returns 2. Check each document's coverage and
findings: clean supported controls clear; supported stored leaks block; mixed
image appearances and optional-layer cases remain incomplete even when a term
is found. Source files remain unchanged.

The installed command was run outside the checkout on all 22 authored cases:
11 labelled selected-field positives and 11 negatives. All 22 expected presence
and gate outcomes matched, including incomplete cases. This is regression
agreement on authored cases, not independent holdout accuracy or per-occurrence
recall. Separate tests cover associated-file metadata with an intentionally
uninspected payload, Unicode controls, malformed metadata, original references,
resource inheritance, limits and report masking.

Poppler renders of normal, nested, inactive-state and invisible appearance
fixtures were visually reviewed. The inactive state displays public text while
the stored alternate state is still found. The invisible fixture displays no
term but retains stored text. Custom ToUnicode controls label text extraction,
not font-shape fidelity or real-world typography. PDFium itself expands the
synthetic ffi ligature; both exact and normalized extraction therefore find ffi.
A separate German sharp-s case verifies opt-in case folding.

## Existing local documents

Nine existing local PDFs were inspected with the installed extended-privacy
profile and an absent synthetic canary. All nine original hashes remained
unchanged. Eight documents reached normal document processing; one was encrypted.
Seven module outcomes were partial and two failed: the encrypted document and
one selected-field traversal limit. The batch returned 2 and retained five
finding records. These documents have no reviewed labels for this run, so no
accuracy/recall/precision is calculated. OCR was not enabled for this nine-file
robustness run. Document-specific reports remain local.

## Source review and unsupported work

The [PDF Association discussion](https://pdfa.org/pdf-a-and-external-references/)
explains why annotation appearances need inspection separately from page text.
The [PDFium public annotation API](https://pdfium.googlesource.com/pdfium/+/refs/heads/master/public/fpdf_annot.h)
distinguishes stored normal/rollover/down appearances. Reading raw appearance
syntax is not sufficient to decode font-encoded text; this implementation uses
the existing pinned native text engine on the detached copy.

General bidirectional reconstruction, exhaustive optional-layer evaluation,
Type3 glyph programs, pattern/soft-mask text, arbitrary unsupported encodings,
image recognition and all unreachable/historical content are not declared
complete. Their presence/limitations must remain visible. Reading order, OCR
quality, independent holdouts and real pilot acceptance have separate phases.

## Verification artifacts

The [22-case installed-command results](verification/phase-three-authored-results.json)
and [sanitized local robustness totals](verification/phase-three-local-robustness.json)
retain the measured denominators. Private document names and report paths are
not committed. The authored fixture manifest records each source hash.

Fresh wheel installation, package source parity, legacy JSON/HTML reference
comparison, installed privacy/accessibility commands and local web upload smoke
checks passed. No source PDF was rewritten.

Final configured suite: **366 passed, zero skips, 114.52 seconds**. Real
veraPDF 1.30.4 and English/Hindi Tesseract best-model integrations were enabled
using the existing local runtimes. Focused representation/profile checks:
86 passed. These are local Linux results; cross-platform CI is separate.
