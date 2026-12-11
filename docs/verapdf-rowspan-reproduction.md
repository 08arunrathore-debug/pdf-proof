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
