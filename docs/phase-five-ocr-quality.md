# Phase 5 checkpoint — measured OCR quality and orientation candidates

The original Phase 5 branch started independently from main `4b3e9cb`.
The historical metrics below describe that checkpoint, not the integrated
Phase 2–5 runtime. This integration preserves the previously verified
Phase 2–4 implementation and the Phase 9 batch workflow. The CLI-only
rotation option remains opt-in; the web interface does not expose it.

## Reproducible evaluation

`python -m scripts.ocr_quality` generates `authored-ocr-stress-v1` from the two
existing SHA-locked, authored English/Hindi image fixtures. Their ground truth,
font provenance and licenses remain in the existing fixture manifests. No font,
model or external executable is redistributed by this change.

There are **26 development cases**: each source with clean, low/high resolution,
quarter-turn rotation, three-degree skew, deterministic noise, blur, low contrast,
two columns, simple table lines, a compressed receipt-like layout and repeated
text; plus one mixed-language layout and one blank negative control. These are
synthetic stress controls, not real invoices, receipts, scans or customers.
Each derivative shares the original source group; none is called a holdout.
The mixed-language case records both source groups. Expected reading order for
columns is left column followed by right column. Only whitespace is collapsed;
case/punctuation remain significant. Hindi CER counts Unicode code points, not
grapheme clusters. Duplicate query phrases are not double-counted.

The evaluator compares PSM 3 and PSM 6, each with/without autocontrast: **104
executions**. Models are checked against the existing pinned best-model lock.
Each row records source/derived/prepared hashes, language, group, settings,
status, CER/WER edit counts and denominators, term TP/FP/FN, wall duration and
optional sampled process-tree RSS. Raw OCR transcripts are never exported.

A term TP is capped by its labelled occurrence count. Additional occurrences
are FP; missing occurrences are FN. Precision/recall describe the supplied
closed set of labelled phrases and absent canary, not arbitrary sensitive data.
Zero denominators are null. CER/WER may exceed 1 for insertions. Execution
failures are scored as empty output so misses cannot disappear, and their
execution statuses remain separately visible. Timeout, missing executable,
invalid UTF-8, nonzero exit and output limits have distinct outcomes.

Run from the checkout:

```sh
python -m pip install '.[test,benchmark]'
python -m scripts.ocr_quality --ocr /absolute/path/to/tesseract \
  --data /absolute/path/to/locked-best-models \
  --out /absolute/path/to/ocr-quality.json
```

Without optional psutil, memory remains explicitly unavailable. With it, RSS is
sampled every 20 ms across the process tree. This is a sampled maximum, not a
hard memory cap or a guaranteed peak. The executable's own output is bounded to
8 MiB and each case has a deadline; the command only evaluates authored inputs.

## Actual local results

Tesseract **5.5.0**, locked English/Hindi best models; all 104 runs completed,
zero timeouts. Full rows and hashes are in
[the quality record](verification/phase-five-ocr-quality.json).

| Configuration | TP / expected occurrences | FP | CER | WER | Total execution time | Maximum sampled RSS |
| --- | --- | --- | --- | --- | --- | --- |
| PSM 3, unchanged | 82 / 90 | 0 | 14.06% | 18.18% | 7.64 s | 90,234,880 bytes |
| PSM 3, autocontrast | 82 / 90 | 0 | 14.06% | 18.18% | 7.62 s | 86,523,904 bytes |
| PSM 6, unchanged | 82 / 90 | 0 | 15.31% | 32.73% | 7.51 s | 93,892,608 bytes |
| PSM 6, autocontrast | 82 / 90 | 0 | 15.31% | 32.73% | 7.43 s | 85,323,776 bytes |

Each configuration has 1,280 reference characters and 165 reference words,
26 cases, and 91.11% supplied-phrase occurrence recall. Autocontrast did not
improve these controls, and PSM 6 made transcription worse. Neither is installed
as a new default. Timing and sampled memory are environment measurements, not
cross-platform guarantees. The eight misses remain in the evidence.

## Product improvement: optional rotation candidates

The CLI accepts `--ocr-orientations quarter-turns` with `--ocr`; the default
`upright` behavior is unchanged. Each rendered page is checked at 0/90/180/270
degrees. The existing OCR deadline covers the complete operation, including
rotation; the page limit is unchanged. Temporary images stay local and are
cleaned by the existing temporary-directory lifecycle.

For one term on one page, candidate counts use their maximum, never their sum.
The review finding lists the candidate angles that recognized it and has no
fabricated bounding box. Multiple views are not independent occurrences.
A later candidate timeout or failure keeps previous review findings while
marking the required OCR stage failed and the gate incomplete. OCR findings
remain separate from native findings, and machine OCR is not certification.

The [real rotated-image control](verification/phase-five-orientation.json)
contains no native text. Upright-only recognition missed its selected phrase;
four candidates recovered it. The original hash remained unchanged. Poppler
rendering was visually inspected to confirm the quarter-turn image. The
installed CLI retained a masked OCR review item in JSON and HTML and returned
**2**, as required for the incomplete OCR-assisted profile. This one improvement
is not folded into the 104-run upright benchmark or promoted into a new score.

```sh
pdfproof check scanned.pdf --profile ocr-assisted --terms terms.txt \
  --ocr /absolute/path/to/tesseract --ocr-data /absolute/path/to/models \
  --ocr-languages eng+hin --ocr-orientations quarter-turns \
  --out report.json --html report.html
```

## Research and remaining work

[Tesseract's official quality guidance](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html)
recommends appropriate orientation, deskewing, resolution and segmentation;
it does not establish a universally best preprocessing recipe. General automatic
skew estimation, adaptive rendering, denoising and arbitrary mixed native/image
quality remain unverified. Four quarter-turn candidates do not deskew a page.
The local web configuration does not yet expose the new option (Phase 9).

[PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) is an Apache-2.0 alternative
with multilingual support, but its engine/model combinations have not been
installed or benchmarked here. No comparative speed/accuracy/memory claim is
made. A separate offline installation, pinned model license review and identical
labelled inputs are required before considering a replacement. Tesseract remains
the established local cross-platform engine.

This checkpoint does not finish the full Phase 5 acceptance matrix: independent
real-document ground truth, realistic invoice/receipt/table corpora, comprehensive
mixed-page evaluation and comparative engine quality remain open. No customer
content was uploaded or used in the labelled denominator.

## Verification

Configured local suite: **325 passed, zero skips, 90.78 seconds**, including
real veraPDF and English/Hindi OCR. Twelve focused quality/orientation/metric
checks passed. An earlier unconfigured focused run skipped the two existing
real OCR tests because their environment variables were absent; the configured
full run executed them. No failed cases or missing occurrences were removed.
Fresh-wheel verification is recorded in the PR after completion.


## Windows CI follow-up

The Python 3.11 and 3.13 Windows jobs in run 50436191982 both failed while
removing a temporary `page.pgm`: Pillow retained the PGM backing file after
its image context exited. Rotation now explicitly owns the input binary stream
and closes it before OCR continues or temporary-directory cleanup begins.
Cleanup errors are not suppressed, and the tests remain enabled on Windows.

Two regression cases use a real tiny PGM and assert closed streams before OCR
and directory cleanup, covering successful rotations and a save failure. The
failure case also preserves the earlier upright review finding. The original
timeout and deduplication tests remain in place. The focused quality suite
passes all 13 tests. The configured full suite passes **327 tests, zero skips,
65.91 seconds**, including real veraPDF and English/Hindi OCR. Fresh-wheel
installation, CLI/web smoke, source parity,
and the real rotated-image control also pass locally. Windows confirmation is
left to the new hosted CI run; local Linux results do not substitute for it.

## Integrated Phase 5 verification (2026-12-24)

Local verification on the exact Phase 4 integration tree
`42dbc1a7cf88acc72848476ff0b1838d3860a16c`, with the Phase 5 changes
integrated, collected 429 tests. The full configured Linux/Python 3.12 suite
ran in two disjoint file-based shards: **215 passed in 138.48 seconds** and
**214 passed in 127.84 seconds**, zero skips. The pinned veraPDF 1.30.4
validator, locked corpus fixtures and English/Hindi best OCR models were
enabled. The focused Phase 5 suite separately passed all 13 tests. A fresh
wheel build, source parity, installed CLI and local web smoke checks passed.
The browser dependency extra remains available; the hosted cross-platform
matrix and Chromium workflow must still verify this integrated revision.

An independently generated rotated image-only synthetic PDF from the locked
English source gave zero OCR findings with upright-only recognition and one
masked review finding with quarter-turn candidates at 180 and 270 degrees.
The maximum count remained one (not two); both CLI profile checks
returned incomplete exit 2 and the source hash remained unchanged. The
current integration does not claim customer-document accuracy or a new
104-execution timing/memory benchmark; the metrics above remain the original
authored-development evidence.
