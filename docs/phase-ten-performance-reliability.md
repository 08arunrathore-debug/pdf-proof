# Phase 10 · Performance and reliability

## Bounded worker shutdown

The PDF inventory worker now has a two-second grace period after termination,
then escalates to a hard kill and waits for at most two more seconds. The queue is
closed after cleanup, and a worker that remains alive reports the distinct
`worker_termination_failed` failure rather than being counted as a completed
inspection. This bounds the explicit join attempts, not an operating-system
guarantee that an unkillable process or its descendants can always be reaped.
The helper handles a worker that exits between the liveness check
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
  --ocr-languages eng --out resource-benchmark-local.json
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
executables; no document is sent to an external service. The integrated runner
checks both JSON and HTML reports for supplied raw sentinel terms and verifies
the complete generated PDF inventory and each hash after use, including OCR and
batch copies/malformed controls.

## Historical local measurement result

The original [historical JSON](verification/phase-ten-resource-benchmark.json)
records three repetitions per synthetic workload on an older dirty worktree based
on ad30da43. It is preserved unchanged, and is not evidence for the integrated
revision. It was measured on Linux
x86_64 with Python 3.14.4, pikepdf 10.18.3, pypdfium2 5.15.2 and psutil 7.2.2.
The installed veraPDF and Tesseract/model versions and model hash are recorded
in the JSON. All runs finished within their configured timeouts. Median wall times were
0.263–0.344 seconds for scoped native-text workloads and 1.630–1.719 seconds for
combined runs that invoked veraPDF 1.30.4. The nested tagged-order self-check
completed in 0.28 seconds and stayed incomplete under its declared review scope.
The image-only native-text case returned 2, as required. OCR-assisted recognition
completed in a median 0.757 seconds. The highest sampled process-tree RSS was
221.68 MB on the 80-page combined case; the OCR run sampled 118.83 MB RSS and
1.80 MB of temporary files. The combined four-document batch (three valid, one
malformed; 13 readable pages) took a median 0.647 seconds and preserved exit 2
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

The original branch reported **341 tests, zero skips**
with the real pinned veraPDF runner/corpus and English/Hindi OCR configured.
At that historical checkpoint, the Phase 9 Chromium workflow also passed at desktop and mobile sizes, including
real CLI cancellation and retry after the worker shutdown change. The fresh-wheel check verified packaged source parity and installed CLI/UI endpoints.


## Integrated qualification measurement

The [integrated measurement JSON](verification/phase-ten-integrated-resource-benchmark.json)
records the clean local qualification snapshot tree `b2f5972c582d3bcb308bb288712271608ce7b64c`
at commit `34e8cf081bc2c92f10227126aa1c997e4f53656e`, before adding this evidence and
documentation. The measured runtime and benchmark source are unchanged by those documentation additions.
Python 3.12.16 on Linux x86_64 (AMD EPYC 7763), pikepdf 10.18.3, pypdfium2 5.15.2,
psutil 7.2.2, inherited Pillow 13.0.0, veraPDF 1.30.4 and Tesseract 5.5.0 were used.
Three repetitions across ten workload/profile combinations plus three mixed batches finished:
33 expected policy outcomes, zero timeouts, both HTML and JSON sentinel checks passed and all
ten generated input PDF hashes remained unchanged, including the OCR PDF and four batch files.
The English OCR benchmark uses its pinned English model; separate configured functional tests cover
English and Hindi. No customer documents are involved.

Scoped native-text medians were 0.529–0.996 seconds. Combined workload medians were
3.029–5.102 seconds. The tagged-order self-check median was 0.647 seconds, OCR-assisted
median 1.695 seconds and mixed batch median 1.769 seconds. The highest sampled process-tree RSS
was 208.33 MB on the 80-page combined case; OCR sampled 95.73 MB RSS and 1.80 MB temporary
storage. These are host-specific measurements, not a speed improvement: the previous measurement
used a different computer and software environment, so the two are not a controlled comparison.

Pillow is an inherited pikepdf runtime requirement, not a new hard pin in this benchmark extra.
The benchmark opens only its fixed synthetic PNG and converts to grayscale. Pillow 13.0.0 is
affected by [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
(CVE-2026-137940); no patched release was listed during qualification. The relevant ImageMath
division/modulo path is not used by the benchmark. This does not establish package-wide safety;
dependency vulnerability clearance remains unresolved pending an appropriate patched release.

The integrated local verification completed **471 tests, zero skips** across two
disjoint shards (236 and 235), using the real pinned veraPDF runner/corpus and
English/Hindi OCR. The focused suite included a real spawned worker which ignores
SIGTERM on POSIX; the helper escalated to SIGKILL and reaped the child within the
bounded test interval. The inherited fresh-wheel smoke passed packaged source
parity, installed CLI reference and policy checks, and loopback UI/API checks.
Current hosted cross-platform and Chromium results remain pending.

## Cross-platform setup follow-up

The integrated Windows real-veraPDF/OCR job exposed a transient HTTP 429 while
provisioning the hash-pinned English/Hindi OCR models, before the OCR tests began.
The original follow-up retry implementation allowed five attempts for transient
transport errors and HTTP 408/429/500/502/503/504. Its recorded configured local
suite result was 476 tests with zero skips at that checkpoint. It capped numeric
`Retry-After` delays at 60 seconds, however, which could retry sooner than a
provider requested, and did not handle the HTTP-date form.

The corrected setup honors both seconds and HTTP-date guidance and uses normal
exponential backoff as a minimum. The total requested sleep budget is 60 seconds
per model, alongside the existing five-attempt limit and request timeout.
If guidance exceeds the remaining budget or is invalid, setup fails with a
defer-and-retry-later message rather than shortening the delay. An unhinted
HTTP 429 permits one conservative 60-second wait if the budget permits it;
another unhinted 429 then defers. Permanent HTTP errors, TLS certificate failures,
and checksum or size mismatches remain immediate failures. Existing verified
models remain unchanged. The tests simulate provider responses and do not
contact the rate-limited provider.

Local qualification of this correction: 19 focused retry tests passed, and
the default complete suite collected 490 tests (485 passed, five skipped).
The excluded real English/Hindi OCR, web OCR and pinned veraPDF/RowSpan cases
require verified local fixtures which were unavailable after the environment reset.
The installed-wheel CLI/UI smoke and package source parity passed. No model
provider requests were made for this qualification; hosted cross-platform real
OCR/validator results at the corrected revision remain required.
