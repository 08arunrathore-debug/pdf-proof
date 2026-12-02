# Phase 1: fixtures and feasibility

The phase 1 engineering exit gate uses generated, synthetic documents. The [fixture manifest](../fixtures/manifest.json) declares the expected number of findings for each listed rule when comparing each file with `approved.pdf`. A finding count is the number of report entries with that rule ID, not the number of text occurrences or changed blocks within one finding. The seeded identifier is public test data.

| Fixture | Purpose | Expected result |
|---|---|---|
| `approved.pdf` | Tagged two-column reference | No supplied-term or order-change finding. |
| `order-swapped.pdf` | Same rendering, changed tag order | One order-change finding and no term finding. |
| `defective.pdf` | Recoverable text under a painted rectangle and changed tag order | One confirmed term finding and one order-change finding. The rectangle is an additional review observation, not proof of visual coverage. |
| `corrected.pdf` | Corrected control | No supplied-term or order-change finding. |

The [manifest-driven CLI test](../tests/test_fixture_manifest.py) checks both the checked-in PDFs and fixtures generated in a temporary directory, uses the approved fixture as the baseline and checks the report against the labels. The term remains masked in exported evidence. It checks input fingerprints as a read-only control. The [feasibility tests](../tests/test_spike.py) separately establish that the term is located within the synthetic rectangle and that the approved and order-swapped pages render identically. The [cropped-page CLI tests](../tests/test_cli_geometry.py) compare reported bounds against rendered pixels at all four supported page rotations.

The [multi-column and sidebar test](../tests/test_phase_one_columns.py) uses a separate synthetic fixture whose physical content order differs from its logical tag order, with multiple paragraphs per column. It verifies the resolved sequence and a tag-only regression on visually identical pages. This is a machine test; it does not substitute for a human or screen-reader review.

Nested-content feasibility has deliberately bounded outcomes, exercised by [the spike tests](../tests/test_spike.py): nested structure with text arrays and explicitly referenced uniquely invoked tagged form streams can resolve; form invocation inside a marked block, reused tagged forms on a page and cyclic forms are rejected as unresolved. These examples do not establish support for arbitrary nested PDF structures. The complete PDF/UA and reading-order checks belong to later phases; no accessibility certification is implied.

From an installed development environment, reproduce the checks with:

```sh
python -m pytest -q tests/test_fixture_manifest.py tests/test_phase_one_columns.py tests/test_spike.py tests/test_cli_geometry.py
```

These synthetic fixtures can complete the engineering feasibility gate, while buyer interviews, human accessibility review and private-pilot validation remain separate tasks.
