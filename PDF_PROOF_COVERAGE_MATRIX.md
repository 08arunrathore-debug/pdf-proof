# Inspection profile contract — implementation in progress

Branch: `feat/inspection-coverage-engine`, based on main `2e4ce51`.
This document describes the new explicit profile interface, not a claim that all
profiles have complete implementations. Existing `--scope` invocations retain
schema 0.1. Explicit `--profile` invocations emit schema 0.2 with an additive
`inspection` record. Exit meanings remain 0 complete/clear within scope,
1 complete/blocking, 2 incomplete, including incomplete with blocking findings.

| Profile | Modules | Mandatory stages | Current limitation |
| --- | --- | --- | --- |
| native-text | Privacy | Native text | Requires supplied terms; images and unsupported text representations remain incomplete |
| standard-privacy | Privacy | Native text, object fields | Field traversal still reports limited coverage; incomplete |
| extended-privacy | Privacy | Native text, object fields, contact discovery, overlay assessment | Discovery and overlay coverage remain partial |
| ocr-assisted | Privacy | Native text, object fields, OCR | Requires local OCR executable and terms; recognition does not prove complete content coverage |
| pdfua-machine | Accessibility | veraPDF | Explicit pinned validator required; excludes reading order and human accessibility review |
| tagged-order | Accessibility | Reading order | Approved baseline and matching manifest required; current limited mapping remains partial |
| combined | Both | All extended privacy stages, catalog presence, reading order, veraPDF | Any unresolved mandatory stage returns 2 |

Coverage percentage counts completed mandatory stages divided by all mandatory
stages in the selected profile. Unknown applicability stays in the denominator.
It is neither document safety nor detection accuracy. Excluded stages retain
their observed results without changing the selected profile's gate.

A missing stage result becomes unsupported. Whole-document errors invalidate all
mandatory stages. The release policy also rejects unknown module states and
contradictions between a completed module and its required stage results.

Each canonical stage has request/applicability/requirement flags, a status,
reason, evidence provenance, location fields and a duration field. Executed stages carry measured durations, excluding separately timed contact/overlay
work from native-text time. Unexecuted or aborted stages retain null timing with
an explicit reason. Native-text page evidence comes from findings and page
limitations; complete object-level provenance remains unimplemented. Document
inspection duration includes worker and validator calls. Remaining provenance
and applicability gaps are not claimed complete.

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
