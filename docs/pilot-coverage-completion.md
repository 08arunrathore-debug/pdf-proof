# Pilot coverage implementation and verification

This extends the merged OCR/validator work. It does not claim that every PDF
representation is supported or that a human pilot has occurred.

## Implemented improvements

| Area | Supported behavior | Deliberate limit |
| --- | --- | --- |
| Overlay assessment | Four local render states compare glyph contribution with/without a later opaque path and with/without the overlapping preceding text. Reports contain reference/suppressed glyph-pixel counts and suppression fraction. | Review evidence at bounded resolution, not proof of safe redaction. Images, patterns, every transparency interaction and arbitrary malformed PDFs are not covered. |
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
paths and transformed forms at all four rotations. Counts are fixture-scoped.

## Verified results

- Full local suite: **251 passed**. Wheel build and clean-environment installed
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
- Full-scope reports deliberately remain incomplete (exit 2): native/object
  traversal limits, optional OCR and human review still apply. A successful
  reference comparison does not make every module complete.

The comprehensive 3,042-document rerun and timing evidence are recorded separately
when complete. Their execution rate is not detection accuracy.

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
