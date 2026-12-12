# PDF/UA rule identities and higher-accuracy local OCR

## Why the earlier rule figure was 95.96%

The earlier audit compared a rule inferred from each fixture's filename with
veraPDF 1.30.4's actual failed rules. That measures filename agreement, not
accessibility accuracy. PDF Proof must preserve the rule IDs emitted by veraPDF.
The corpus README identifies the outlines as fixture documentation:
[corpus README at the audited revision](https://github.com/veraPDF/veraPDF-corpus/blob/bb75f4f0073d9350dfd058c0162a367e6fadf25e/README.md).

We inspected all 12 discrepancies against their PDF outlines and the PDF/UA-1
profile embedded in the pinned 1.30.4 CLI JAR. The version/hash-bound
[reviewed expectations](../tests/corpus/verapdf-ua1-expectations.json) distinguish:

| Fixture condition | Filename rule | Profile rule matching the condition | Cases |
| --- | --- | --- | ---: |
| Circular structure role mapping | 7.1:5 | 7.1:6 | 1 |
| Missing or empty embedded-file F/UF entries | 7.18.7:1 | 7.11:1 | 4 |
| Multiple table captions | 7.2:3 | 7.2:39 | 1 |
| Table caption in the middle | 7.2:3 | 7.2:16 | 1 |
| List caption position/multiplicity | 7.2:19 | 7.2:40 | 2 |
| TOC caption position/multiplicity | 7.2:27 | 7.2:28 | 2 |
| Excessive table row span | 7.2:41 | **Unresolved:** validator emits 7.2:42 | 1 |

Eleven discrepancies have a reviewed rule identity. The last fixture explicitly
sets an excessive RowSpan: rule 41 addresses row spans, while the emitted rule
42 addresses column spans. This is not sufficient evidence for changing its
expectation. It remains an upstream fixture/validator discrepancy. No result is
remapped merely because a different rule was observed, and no 100% conformance
accuracy is claimed. Source PDFs remain unchanged.

Run the independent real-binary recheck:

```sh
python -m scripts.verify_verapdf_corpus tests/public-corpus/audit-manifest.json \
  --validator /absolute/path/to/verapdf --out tests/public-corpus/ua1-reviewed.json
```

This compares every failed rule ID/count in raw XML to the parser result, verifies
exit status and input hashes, and records filename and reviewed expectations
separately. It returns nonzero for execution/parser failures **or unresolved
expectations**. The manifest must first be populated using the public corpus
fetch procedure. This is an additional developer validation, not a scan-time
network dependency.

## OCR selection and installation

PDF Proof uses local Tesseract with the LSTM engine. For accuracy-oriented scans,
use the upstream `tessdata_best` models instead of distribution defaults. Upstream
reports its best model set gives better evaluation results at a speed cost;
there is no claim it is universally the best OCR engine for every document.
Both Tesseract and these models use Apache-2.0. See the official
[model comparison](https://tesseract-ocr.github.io/tessdoc/Data-Files.html) and
[model repository](https://github.com/tesseract-ocr/tessdata_best).
PaddleOCR is a free Apache-2.0 alternative with broader document-processing
pipelines; it is not integrated or benchmarked here, so its advertised results
are not presented as PDF Proof accuracy.

The installed Python package includes the isolated PDFium renderer. Install
Tesseract, then explicitly download verified models (Poppler is an optional
`--ocr-renderer` override):

```sh
# Debian/Ubuntu
sudo apt-get install tesseract-ocr
# macOS (Homebrew)
brew install tesseract
# Windows (Scoop, after installing Scoop)
scoop install tesseract

# From the PDF Proof repository, with its Python environment active:
python -m pip install .
python scripts/prepare_ocr.py --out .venv/ocr-best --languages eng+hin
```

The setup command downloads only English and/or Hindi selected from the pinned
[model lock](../tests/corpus/ocr-models.json), verifies size and SHA-256, and refuses
to overwrite an existing different model. It runs only when explicitly invoked.
For another language, provision its Tesseract LSTM model separately and pass its
local directory and language code; that model has not been validated by this lock.
On Windows use the path to `tesseract.exe`; on macOS/Linux use the
installed executable paths. Find them with `where.exe` or `command -v`.

```sh
pdfproof check candidate.pdf --checks privacy --terms private-terms.txt \
  --ocr /absolute/path/to/tesseract \
  --ocr-data .venv/ocr-best --ocr-languages eng+hin \
  --out report.json --html report.html

pdfproof-web --port 0 --ocr /absolute/path/to/tesseract \
  --ocr-data .venv/ocr-best \
  --ocr-languages eng+hin
```

In the browser, select full scope, enable privacy, supply sensitive terms and
check **Review image text with local OCR**. Executable/model paths are selected
by the server operator, never accepted from browser requests. OCR is opt-in and
performs no scan-time downloads or remote calls. Missing models fail explicitly.
Recognized text and model paths are not included in findings or diagnostics.
Native findings survive an OCR failure; full coverage stays partial and exit 2.

The existing 25-page, 2400-pixel, 8 MiB and shared OCR timeout limits still apply.
Best models can take longer and hit the time budget; set an appropriate CLI
`--timeout` after measuring your inputs. OCR can misread text and cannot recover
pixels hidden by an opaque overlay. It does not validate PDF/UA or detect faces.

## Earlier best-model verification results

The [recorded OCR results](best-ocr-results.json) identify the exact tested wheel,
model revision/hash and environment. The installed CLI completed all 77 TB3
inputs with `tessdata_best` English: all 77 OCR stages finished within their
limits and stayed partial. There were OCR review findings in 73 documents.
All 207 labelled term/document combinations across 60 labelled fixtures were
observed at least once through native inspection or OCR, with no missing labelled
terms. This is the same term-presence result as the earlier default-model run;
it does not establish that best models improved accuracy on this corpus, nor
measure OCR-only or per-occurrence recall or false positives.

Real synthetic image-only tests also passed using English best models and using
`eng+hin` together. The latter checks multilingual engine/model execution on
English text, not Hindi recognition accuracy. The configured browser adapter
produced masked JSON/HTML with partial OCR coverage, and a keyboard-driven browser
submission completed successfully. That earlier run covered Linux only. Subsequent real English and Hindi fixtures
now pass on Linux, Windows and Intel macOS, including the configured browser
adapter; see the [OS versions and measurements](pilot-os-ocr-results.json).
Those synthetic images do not establish real-world accuracy.

## Real validator recheck outcome

The [recorded validator results](verapdf-reviewed-results.json) show:

- 297/297 executions completed, with **100% raw XML/parser rule-ID and failed-check
  count agreement**, correct validator exit statuses and unchanged input hashes.
- Filename-derived agreement stays **285/297 (95.96%)**, retained as historical
  evidence rather than rewritten.
- Source-reviewed, version/hash-bound rule expectations agree in **296/297
  (99.66%)**. The remaining row-span fixture is explicitly unresolved.
- The recheck command returned 1 as designed because that expectation remains
  unresolved. It is not a validator execution failure, nor a parser failure.

The full regression run passed **220 tests** with real veraPDF and best-model OCR
configured. After adding final browser and expectation edge cases, the final
focused suites passed **36 tests**. The separate real `eng+hin` image-only test
passed. The wheel rebuilt successfully and passed clean-environment installation
and installed privacy/accessibility CLI smoke checks. Compile and diff checks
also passed. Tests are not a general accuracy or conformance percentage.

Current resolver/reference and full-suite evidence is recorded in the
[pilot coverage extension](pilot-coverage-completion.md); the counts above identify
the earlier validator-specific audit, not the latest complete test suite.
