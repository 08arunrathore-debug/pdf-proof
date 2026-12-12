# Reproduction prepared for upstream: RowSpan fixture rule identity

Status: **prepared, not posted**. This is an unresolved fixture/validator/profile
interaction, not a confirmed diagnosis of an upstream implementation defect.

- Validator: veraPDF 1.30.4, PDF/UA-1 profile.
- [Pinned corpus fixture](https://github.com/veraPDF/veraPDF-corpus/blob/bb75f4f0073d9350dfd058c0162a367e6fadf25e/PDF_UA-1/7.2%20Text/7.2-t41-fail-a.pdf).
- SHA-256: `f2080431e5e620790cf3a4c0fcbd3c578e2df515aa217c89b16d6eb5f91b4c54`.
- The fixture outline identifies an excessive RowSpan in a header cell.
- The pinned profile's 7.2:41 concerns row-span consistency; 7.2:42 concerns
  column-span consistency. Actual XML reports failed rule **7.2:42**.

```sh
verapdf --version
verapdf --format xml --flavour ua1 7.2-t41-fail-a.pdf > report.xml
```

Expected question for maintainers: is column-span failure intentional as a
consequence of the malformed row span, or should 7.2:41 also fail? Is the filename
expectation obsolete? Please identify the intended target condition before
changing the fixture or expectation.

The existing [reviewed evidence](verapdf-reviewed-results.json) preserves the
actual rule, counts and unresolved expectation. The [source-bound lock](../tests/corpus/verapdf-ua1-expectations.json)
requires the exact fixture hash/revision and validator version. PDF Proof does not
substitute 7.2:41 for an observed 7.2:42, disable the rule or count this case as
agreement. Independent raw XML/parser agreement was 297/297.

## Diagnosed behavior and independent controls

The pinned validation model source at
[`b9ee5a3388ef7a888b53ba8958198801d2921083`](https://github.com/veraPDF/veraPDF-validation/blob/b9ee5a3388ef7a888b53ba8958198801d2921083/validation-model/src/main/java/org/verapdf/gf/model/impl/pd/gfse/GFSETable.java)
explains the observed path: `getNumberOfRows` derives the row count using the
first cell's RowSpan and advances its row iterator by that span. The original
fixture has three TR elements, four starting cells in each TR, and first-header
RowSpan 5. The model derives five rows; the occupied first column then causes
`checkRegular` to encounter a row with too many columns and set
`numberOfRowWithWrongColumnSpan`. Thus rule 42 is a reproducible consequence of
this model, not a parser mislabel or an undetected malformed table. This diagnosis
does not settle whether rule 41 should also fail or the fixture should change.

The source-bound [diagnostic command](../scripts/diagnose_verapdf_rowspan.py)
validates the original hash, changes only temporary copies, retains all actual
failed rule IDs, and checks these independently specified table-rule outcomes:

| Case | Expected and observed table rules |
| --- | --- |
| Original, first header RowSpan 5 | 7.2:42 |
| First header RowSpan changed to 1 | None of 7.2:41/42/43 |
| Span 5 moved to second header; first header span 1 | 7.2:41 |

[Recorded real-binary results](verification/verapdf-rowspan-diagnosis.json) confirm
all three controls and unchanged original bytes. Other rule results are retained;
“no table-span rule” does not mean a mutated PDF is globally compliant. The
prepared upstream question remains valid; original filename agreement stays
false, independently of the passing diagnostic controls.

```sh
python -m scripts.diagnose_verapdf_rowspan /path/to/7.2-t41-fail-a.pdf \
  --validator /path/to/verapdf --out rowspan-diagnosis.json
```

CI checksum-provisions this fixture and runs these real controls on Linux,
Windows and Intel macOS. A validator error, changed rule path or modified source
fails the controls; it is never recorded as successful diagnosis.
