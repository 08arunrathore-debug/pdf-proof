# Phase 7 checkpoint — corpus grouping and supervised eligibility

The new metadata-only partition driver keeps whole source families together and
joins families transitively when any declared SHA-256 is identical. Whole-source
grouping is deliberately conservative: variants from one repository cannot leak
across development/calibration/holdout partitions. This is not visual or semantic
near-duplicate discovery. Cross-source near-duplicate review remains required.

Assignments require a schema-1 review record with a source's license review,
near-duplicate review, reviewer/date, exposure history and requested partition.
Every unique hash in an eligible family also needs reviewed per-rule boolean
expected outcomes with provenance, one unique nonblank rule ID each. Duplicate
or contradictory labels quarantine the family rather than supplying a metric. Missing review, conflicting joined-family
partitions, missing labels or an exposed holdout request quarantine the entire
family. No random split manufactures an independent holdout. Records are input
metadata and declared review evidence; the driver cannot authenticate a human
reviewer or establish labels' scientific correctness.

The four permitted eligible partitions are development, regression, calibration
and holdout. Quarantine is separate and ineligible for supervised metrics. The
metadata runner does not parse PDFs or claim their bytes match the lock: the
existing download/audit hash checks remain required before evaluation. It does
not generate detection precision/recall from processing counts.

## Reproduction

```sh
python -m scripts.corpus_partitions tests/corpus/public-sources.json \
  --review /absolute/path/to/review.json --out /absolute/path/to/partitions.json
```

The review shape is:

```json
{
  "schema_version": 1,
  "sources": {
    "source/repository": {
      "license_review": "Reference to the reviewed license record",
      "near_duplicate_review": "Reference to the cross-source family review",
      "reviewer": "Actual reviewer identity",
      "reviewed_at": "Actual review date",
      "exposure": "development",
      "partition": "regression"
    }
  },
  "labels": {
    "FULL_DOCUMENT_SHA256": [
      {"rule_id": "RULE-ID", "expected": false,
       "provenance": "Actual ground-truth record", "reviewer": "Actual reviewer"}
    ]
  }
}
```

This is a structural template, not an actual review or evidence of a negative
finding. An independent holdout requires exposure `unseen`; previously evaluated
public cases must remain development/regression/calibration as appropriate.
Exit 2 means at least one quarantined record or invalid metadata. Exit 0 means
the declared review contract was satisfied, not that the product passed a PDF.
The driver refuses to overwrite either input manifest, including hard-link
aliases, and bounds metadata size and record count. PDF files are never opened or rewritten.

## Actual inventory control

The existing locked public metadata contains **3,033 entries**, **2,986 distinct
declared hashes**, **47 duplicate source entries**, and **seven conservative
joined source families**. Running with an explicitly empty review manifest
correctly quarantines all 3,033 records and returns 2. This tests the eligibility
gate; it does not assert that existing source documents have no ground truth.
The source lock and empty-review hashes are recorded with
[the aggregate result](verification/phase-seven-partition-inventory.json).
Per-document source locks remain in their existing manifest; PDFs and terms
are not duplicated into this record.

Seven targeted tests cover exact duplicates across repositories, transitive
family confinement, conflicting partitions, exposed holdouts, missing or invalid
labels, malformed hashes and stable assignments. The “reviewer” strings in unit
fixtures are explicitly synthetic test data; no human review is claimed.

## Still required

A reviewed source/near-duplicate/license record and per-rule label provenance
must be assembled before eligible supervised partitions are published. Real
independent holdout measurements, per-rule/per-occurrence accuracy and OCR/
accessibility quality remain unclaimed. Existing filename-based validator
expectations are not silently promoted into independently reviewed labels.
The previously reported public processing totals and this metadata inventory
are not a detection-accuracy denominator.

Original independent checkpoint local full suite: **321 passed, zero skips, 62.81 seconds**,
including real validator and English/Hindi OCR. Seven partition tests passed.
The metadata CLI returned expected exit 2, retained all 3,033 quarantine records
and left the source lock unchanged. An earlier run was interrupted before
completion when the CI investigation arrived; it is not counted as a pass.

## Integrated Phase 7 verification (2026-12-24)

Integration on the Phase 6 tree `7354fc19bb163cb17c6dbbe29adab5d7a4be5990`
retains the preceding phases and changes no package scanner code or dependency
requirements. Two synthetic controls reproduced eligibility and input-protection
defects in the original partition driver: contradictory labels for one rule
qualified a holdout, and an output hard-linked to an input overwrote its bytes.
Duplicate or contradictory rule labels now quarantine the family; output aliases
to either input are rejected before publication. Five regression test instances
cover the fixes and controls, and all 12 Phase 7 tests passed.

The actual locked 3,033-entry metadata-only inventory again returned exit 2
with all 3,033 entries quarantined, 2,986 distinct declared hashes, 47 duplicate
source entries and seven joined families. The input manifest SHA-256 was
unchanged; no PDF bytes were read and no accuracy denominator or actual
reviewed holdout was created.

All **455 collected tests** passed in two disjoint file-based local
Linux/Python 3.12 shards: **228 passed in 206.98 seconds** and **227 passed
in 157.97 seconds**, zero skips, with the SHA-locked veraPDF 1.30.4 corpus
and English/Hindi OCR models configured. The unchanged installed package
was verified byte-for-byte against all 31 scanner/UI package files before
the configured suite. A fresh wheel build, source parity, installed CLI
and local web smoke checks passed separately. Cross-platform hosted CI
remains required for this integrated revision.
