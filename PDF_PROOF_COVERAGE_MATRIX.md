# Inspection profile contract

Branch: `feat/inspection-coverage-engine`, now incorporating main `65fad9e` (PR #53).
This document describes the new explicit profile interface, not a claim that all
profiles have complete implementations. Existing `--scope` invocations retain
schema 0.1. Explicit `--profile` invocations emit schema 0.2 with an additive
`inspection` record. Exit meanings remain 0 complete/clear within scope,
1 complete/blocking, 2 incomplete, including incomplete with blocking findings.

| Profile | Modules | Mandatory stages | Current limitation |
| --- | --- | --- | --- |
| native-text | Privacy | Native text | Requires supplied terms; images and unsupported text representations remain incomplete |
| standard-privacy | Privacy | Native text, object fields | Can complete for strictly supported native pages plus observed selected-field traversal; other content remains excluded |
| extended-privacy | Privacy | Native text, object fields, contact discovery, overlay assessment | Discovery and overlay coverage remain partial |
| ocr-assisted | Privacy | Native text, object fields, OCR | Requires local OCR executable and terms; recognition does not prove complete content coverage |
| pdfua-machine | Accessibility | veraPDF | Explicit pinned validator required; excludes reading order and human accessibility review |
| tagged-order | Accessibility | Reading order | Approved baseline and matching manifest required; current limited mapping remains partial |
| combined | Both | All extended privacy stages, catalog presence, reading order, veraPDF | Any unresolved mandatory stage returns 2 |

Coverage percentage counts completed mandatory applicable stages divided by
mandatory applicable stages. Declared mandatory counts and verified inapplicable
counts are also reported. Unknown applicability stays in the denominator.
It is neither document safety nor detection accuracy. Excluded stages retain
their observed results without changing the selected profile's gate.

All selected-field families record timed traversal outcomes. A family
with no selected strings is inapplicable only after a completed presence check,
not because extraction failed. Standard privacy can exclude the selected-field
stage only when every family establishes scoped absence and related inventories
complete. Malformed XML and traversal limits never establish absence.

A missing stage result becomes unsupported. Whole-document errors invalidate all
mandatory stages. The release policy also rejects unknown module states and
contradictions between a completed module and its required stage results.

Each canonical stage has request/applicability/requirement flags, a status,
reason, evidence provenance, location fields and a duration field. Executed stages carry measured durations, excluding separately timed contact/overlay
work from native-text time. Unexecuted or aborted stages retain null timing with
an explicit reason. Stage page evidence is attributed by extractor, with native-text page limitations
and verified numeric reading-order anchors preserved. Selected-field evidence
adds indirect object numbers/generations and source/page references, labeled as
inspected containers. Unavailable or direct-object provenance remains unrecorded. Document
inspection duration includes worker and validator calls. Reference lists are capped at 256 with an explicit truncation flag; this limits
reporting rather than stopping inspection.

Example:

```sh
pdfproof check candidate.pdf --profile native-text --terms terms.txt \
  --out report.json --html report.html
pdfproof check candidate.pdf --profile pdfua-machine --verapdf /path/to/verapdf \
  --out machine.json --html machine.html
```

No profile certifies universal privacy, irreversible redaction, WCAG compliance,
or human assistive-technology usability. Schema 0.2 preserves existing document,
findings, coverage and policy fields, adds `inspection`, and derives module state
from the selected mandatory stages. Schema-aware consumers should explicitly
accept 0.2 before using `--profile`.

## Standard privacy scope

`--profile standard-privacy --terms terms.txt` requires both strict supported
native-text inspection and observed successful traversal of selected reachable
string fields. The field scope is versioned `selected_reachable_string_fields_v5`:
document information strings; attachment reference names/descriptions; supported
annotation fields and rich text; supported link destinations; bookmarks; bounded
XMP; marked-content replacement text; AcroForm values/names/options; static XFA
packet strings; structure
ActualText/Alt strings; static JavaScript action strings and name-tree keys; and
selected URI, remote-GoTo, launch, submit-form, import-data and named-action
target strings. JavaScript source is scanned as text only and is never executed;
runtime-built values remain outside scope and make the JavaScript family partial.
External targets are scanned as stored strings but never followed or launched;
that family remains partial with `external_action_target_not_followed`. Evidence records
the inspected string count and extractor source counts, never the strings
themselves.

Embedded payloads, prior revisions, unselected dictionary keys, unsupported value
types and visual-appearance certification are explicitly excluded. This profile
does not inspect every byte or certify irreversible redaction. A traversal error,
malformed XML, failed related inventory, image content, unsupported Form or text
mapping keeps the result incomplete. Extended/combined privacy stages retain
their broader incomplete outcomes; they are not promoted by the standard scope.

## Selected-field v5 extension

The original eleven families plus annotation appearances, optional-content
metadata, JavaScript actions, external actions and XFA forms now have separate
observations.
Supported native appearance states,
nested Forms and mixed XML values are inspected without pretending their text
has visible page rectangles. Selected AF metadata is also found on annotations,
structure elements, reachable XObjects and appearances; payload contents remain
uninspected. Static JavaScript action strings are checked in catalog, page,
annotation, form, bookmark, and JavaScript name-tree locations. Script execution
and runtime-generated values are excluded; a reachable JavaScript action keeps
the JavaScript family partial. URI, GoToR, GoToE, Launch, SubmitForm, ImportData
and Named targets are inspected only for selected stored strings. Remote
documents are never opened and launch actions are never executed. These targets
remain partial because their referenced content is not followed. XFA packet
strings are checked without executing form scripts or evaluating dynamic layout;
an XFA form therefore keeps this family partial. Optional-layer content, unsupported appearance
representations and unverified bidirectional mapping keep the required check
incomplete.
See [Phase 3 scope, limits and evidence](docs/phase-three-content-coverage.md).
