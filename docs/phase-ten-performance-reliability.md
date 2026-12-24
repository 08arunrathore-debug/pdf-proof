# Phase 10 · Performance and reliability

## Bounded worker shutdown

The PDF inventory worker now has a two-second grace period after termination,
then escalates to a hard kill and waits for at most two more seconds. The queue is
closed after cleanup, and a worker that remains alive reports the distinct
`worker_termination_failed` failure rather than being counted as a completed
inspection. The helper handles a worker that exits between the liveness check
and the operating-system stop request. Normal worker timeouts remain
`worker_timeout`; a process that exited without a result remains `worker_failed`.

Existing input, page, object, output, OCR, validator and web limits remain in
effect. A separate failure-isolation test creates an oversized and malformed
file beside valid files and proves the rest of the batch is still inspected.
Phase 9 provides bounded single-worker scheduling, cancellation of the CLI and
its descendants, and cleanup before the local server removes its workspace.

## Reproducible resource workloads

Install the optional measurement dependencies and run:

```sh
python -m pip install '.[benchmark]'
python scripts/resource_benchmark.py \
  --repeats 3 --scale 1 --image-edge 1400 \
  --verapdf /path/to/verapdf \
  --ocr /path/to/tesseract --ocr-data /path/to/tessdata_best \
  --ocr-languages eng --out docs/verification/phase-ten-resource-benchmark.json
```

The generator creates small native text, 80-page, table-heavy, 8-page nested
two-column tagged, 5.88 MB image-heavy and mixed 4-document/13-page batch
inputs. The batch deliberately includes one malformed file and retains its
error while processing the others. A local English image-only OCR case is added
only when a Tesseract executable is explicitly supplied. The tagged-order case
uses an approved baseline generated from the same synthetic PDF solely for the
benchmark; it does not create a customer approval.

The runner records each input hash, exact installed library and external tool
versions, total wall time, per-page duration, the product's measured inspection
stage time, the residual between stage time and wall time, sampled peak RSS for
the CLI process tree, and sampled temporary-directory size. Resource sampling
runs every 20 ms. Tesseract and veraPDF remain optional, local, explicit
executables; no document is sent to an external service. Reports are scanned for
the supplied benchmark term and all generated PDFs are hash-checked after use.

## Local measurement result

The checked-in JSON records three repetitions per synthetic workload on Linux
x86_64 with Python 3.14.4, pikepdf 10.18.3, pypdfium2 5.15.2 and psutil 7.2.2.
The installed veraPDF and Tesseract/model versions and model hash are recorded
in the JSON. All runs finished within their configured timeouts. Median wall times were
0.28–0.31 seconds for scoped native-text workloads and 1.55–1.83 seconds for
combined runs that invoked veraPDF 1.30.4. The nested tagged-order self-check
completed in 0.28 seconds and stayed incomplete under its declared review scope.
The image-only native-text case returned 2, as required. OCR-assisted recognition
completed in a median 0.62 seconds. The highest sampled process-tree RSS was
222.5 MB on the 80-page combined case; the OCR run sampled 118.6 MB RSS and
1.80 MB of temporary files. The combined four-document batch (three valid, one
malformed; 13 readable pages) took a median 0.63 seconds and preserved exit 2
and the malformed-file error. Exact per-run data and nearest-rank p95 values are
in the JSON.

These measurements are for repeatable synthetic inputs on one host and only three runs per case. Sampled RSS
and temporary storage are lower bounds and can miss peaks between samples. The
combined timing includes the real validator subprocess. The reported
post-inspection overhead is a residual combining process startup, policy and
report work; it is not an isolated renderer benchmark. Three repetitions are
too few for service-level targets. These results do not establish customer
throughput, production memory limits, real-document performance or general
safety.

## Remaining Phase 10 limits

The image workload is a synthetic uncompressed image resource, not a broad
scanner corpus. The tagged workload exercises a nested two-column sequence, not
all complex tables, reused forms or damaged parent trees. Real customer batch
size distributions, storage quotas, concurrent browser users and longer-run
memory behavior remain unmeasured. No parser optimization was made without
profile evidence that justified changing it.

The final local verification on this branch completed **341 tests, zero skips**
with the real pinned veraPDF runner/corpus and English/Hindi OCR configured.
The Phase 9 Chromium workflow also passed at desktop and mobile sizes, including
real CLI cancellation and retry after the worker shutdown change. The fresh-wheel check verified packaged source parity and installed CLI/UI endpoints.
