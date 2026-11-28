# PDF Proof: feasibility spike

This repository starts the fixture and feasibility phase described in [the build plan](PDF_Proof_Build_Plan.md). It is not yet a release checker: it does not produce a report or implement the planned CLI, policy, worker isolation, veraPDF integration, or complete privacy and accessibility checks.

## Run

Requires Python 3.10 or newer and pip. From the repository root:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m spike.fixtures
python -m pytest -q
```

The fixture generator rewrites the synthetic PDFs in `fixtures/`. The [manifest](fixtures/manifest.json) labels the expected outcomes. The synthetic identifier is intentionally public test data, not a real secret. The tests verify that the covered identifier remains extractable and localized, that swapping tags changes the extracted sequence, and that the separate order-only pair renders identically.

## Findings and limits

- PDFium returns character bounds in PDF page coordinates for the simple, unrotated fixture. The rectangle is painted after the identifier; the test demonstrates extraction and a location within the rectangle, not general overlay detection or proof of visual coverage.
- The structure probe resolves direct page references and integer MCIDs containing simple `Tj` text. The two columns in the fixture use a simple flat structure. It raises an error for several unsupported mappings, including nested marked content, external property dictionaries, text arrays and form XObjects encountered inside marked content. It is not a complete parser and must not be used to claim accessibility coverage.
- Rotated and cropped page transforms, nested content references, ActualText, other extraction sources, cycles and bounded traversal remain to be investigated. No PDF/UA conformance claim is made for these hand-built fixtures.
- Phase 0 buyer interviews and human review require participants and have not been performed.

The coordinate spike in `spike/geometry.py` maps PDF user-space rectangles through a crop box and clockwise page rotation to normalized displayed coordinates. Tests compare all four rotations against actual PDFium-rendered pixels. This establishes the transform for simple page content; text extraction on more complex pages still needs integration and validation. A synthetic nested form XObject is explicitly rejected by the narrow structure probe; resolving nested content remains future work.
