# Hardening evidence and limits

## Reproducible synthetic measurements

```sh
python scripts/benchmark.py --repeats 5 --out benchmark.json
python scripts/audit_dependencies.py --out runtime-licenses.json
```

The checked-in [benchmark result](verification/synthetic-benchmark.json) records
four generated one-page fixtures, each run five times through full and scoped
workflows (40 CLI processes). It records CPU/OS/architecture/Python/dependency
versions, the source revision, input integrity, per-rule distinct-case counts,
and per-fixture median/p95 wall-clock time. The script/manifest hashes and
working-tree-dirty flag disambiguate uncommitted measurement tooling from the
recorded base revision. Paths, hostnames, document contents
and supplied terms are not emitted. Each process includes startup, inspection
and JSON/HTML output; p95 uses nearest rank, with no warmup excluded.

Three rules have explicit positive/negative labels: native known-term matching,
simple rectangular overlay observations, and tag-order regression. This is not
coverage for every engine rule. Four fixture cases are too small to estimate
real-world precision, scanner safety or production performance. The recorded
rates must not be used as pilot/customer metrics. Overlay and reading-order
findings remain review items. Full-scope runs return 2, including clean controls;
scoped runs return their labeled 0/1 outcomes. Unexpected counts or exit codes
make the measurement command fail instead of writing a success result.

See the JSON for exact measured times and environment. Input hashes remained
unchanged. No raw report, user PDF, or private terms file is committed with these
aggregate results. The benchmark generates its own synthetic files in temporary
storage and cleans them up.

## Runtime distribution notices

The [runtime notice inventory](verification/runtime-licenses.json) walks installed
runtime requirements (excluding test extras), records resolved package versions,
license metadata, and SHA-256 for upstream dist-info license files. It does not
copy installed paths or redistribute upstream binaries. Re-run it in each
proposed distribution environment; this Linux snapshot does not audit Windows
or macOS native libraries. Preserve the upstream notice files in any bundled
installer. Optional veraPDF/Java remain separately installed and need their own
notice review. See the [dependency handoff](phase-five-integration.md).

The project LICENSE remains PolyForm Noncommercial 1.0.0. This work does not
change it or authorize commercial use. The inventory is engineering evidence,
not legal compliance certification, and cannot close a distribution-specific
license audit before a distribution format is selected.

## Remaining launch gates

Use the [acceptance record](pilot-acceptance.md) to capture real human results:
screen-reader agreement, independent installation and two consecutive releases.
These remain unperformed. Reviewer-confirmed precision, real false-block rates,
repeat use and willingness to pay are unknown. Pilot-specific defects cannot
be fixed before they are observed. OCR, embedded payload/prior-revision inspection
and unsupported complex tag patterns remain explicitly limited/out of scope for
this pilot; they are not silently counted as completed checks.

No release is published. A versioned review wheel is produced by the existing
build/smoke commands; publication remains a separate maintainer action after the
human and distribution gates are satisfied.


## Phase 10 reliability measurements

The original four-fixture benchmark is retained as a labeled correctness
control. The expanded, optional [historical resource benchmark](verification/phase-ten-resource-benchmark.json),
with a separate [integrated qualification run](verification/phase-ten-integrated-resource-benchmark.json),
adds page-count, nested tagged, table, image, mixed-batch and configured OCR
workloads. It reports process-tree RSS and temporary size sampled every 20 ms,
wall and stage timings, exact tool versions and input hashes. A run is a host
snapshot, not a customer SLA or representative capacity guarantee. See the
[method and limitations](phase-ten-performance-reliability.md).

The inventory worker shutdown now bounds terminate/join and escalates to kill;
termination failure has its own incomplete reason. The tests cover both the
normal stop and the race where a process exits just before the OS stop request.
