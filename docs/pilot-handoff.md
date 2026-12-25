# PDF Proof pilot handoff

This handoff is for a supervised evaluation of the current wheel on synthetic
or explicitly approved local PDFs. PDF Proof runs locally and does not upload
documents. A report is evidence for the declared inspection scope, not a
certificate that a document is safe or accessible. Reports omit source paths by
default but contain fingerprints; the CLI can include paths only through the
explicit `--include-input-paths` option. Keep PDFs, terms and reports private.

## 1. Install and check the local environment

Use Python 3.11 or newer. The project wheel installs the core checker; Tesseract,
OCR models, Java and veraPDF are separate optional local tools. Installation may
need network access for pip dependencies, but scanning does not.

Linux or macOS:

```sh
python3 -m venv pdfproof-env
./pdfproof-env/bin/python -m pip install /path/to/pdf_proof_spike-0.1.0-py3-none-any.whl
./pdfproof-env/bin/pdfproof doctor --json
./pdfproof-env/bin/pdfproof-web
```

Windows PowerShell:

```powershell
py -3 -m venv pdfproof-env
.\pdfproof-env\Scripts\python.exe -m pip install C:\path\pdf_proof_spike-0.1.0-py3-none-any.whl
.\pdfproof-env\Scripts\pdfproof.exe doctor --json
.\pdfproof-env\Scripts\pdfproof-web.exe
```

Keep the terminal open and open the loopback URL it prints. `doctor` checks the
core runtime without opening PDFs or making network requests. To check optional
local tools, pass their explicit paths and languages, for example:

```sh
pdfproof doctor --verapdf /path/to/verapdf --ocr /path/to/tesseract \
  --ocr-data /path/to/tessdata_best --ocr-languages eng+hin --json
```

This confirms tool versions and nonempty model files; it does not prove model
quality. See the [packaging handoff](phase-eleven-packaging-handoff.md) for the
wheel and dependency boundaries.

## 2. Run the synthetic workflow

From a source checkout, generate the three synthetic demo PDFs and a synthetic
known-term file:

```sh
python -m spike.fixtures
python -c "from pathlib import Path; Path('synthetic-terms.txt').write_text('SYNTHETIC-ID-4826\\n', encoding='utf-8')"
```

In the browser, choose **Known terms · native page text**, select
`fixtures/defective.pdf`, provide `synthetic-terms.txt`, and run the check. The
seeded match must produce a blocking result for the declared scope. Repeat with
`fixtures/corrected.pdf`; it should be clear within that scope. A check with
incomplete coverage is not clear: exit/status **2** takes precedence over a
finding. Native-text scope does not inspect metadata, forms, annotations,
replacement text, images, OCR or accessibility.

Then try **Combined privacy and accessibility** on `fixtures/defective.pdf`.
This demonstrates the broader report and seeded reading-order change, but the
full workflow remains incomplete and should show that limitation. The overlay
assessment is a separate review item; it is not proof that a visual rectangle
permanently removed content. Open the HTML report in its new tab and compare its
coverage and finding totals with the JSON download.

For a command-line version of the scoped result:

```sh
pdfproof check fixtures/defective.pdf --checks privacy --scope native-text \
  --terms synthetic-terms.txt --out defective.json --html defective.html
pdfproof check fixtures/corrected.pdf --checks privacy --scope native-text \
  --terms synthetic-terms.txt --out corrected.json --html corrected.html
```

The expected statuses are 1 for the seeded defective file and 0 for the
corrected file, provided both complete within native-text scope. Full-scope
checks commonly return 2 because some required inspection stages remain partial.
Keep the synthetic files and reports local or remove them after the exercise.

## 3. Capture human acceptance

The maintainer should ask an unfamiliar developer to install the wheel and
perform the synthetic exercise without editing Python. Separately, an
accessibility reviewer should compare the approved, swapped and corrected
fixture reading sequence with a real screen reader. If participants later
consent to a private pilot, run two consecutive releases using only approved
documents. Record outcomes in the [pilot acceptance record](pilot-acceptance.md).

Do not enter customer names, paths, fingerprints, document excerpts or supplied
terms in shared notes. Record a missing observation as unverified rather than
inferring success from CI. Buyer interviews, participant consent, paid-pilot
interest, customer accuracy and reviewer acceptance have not been demonstrated.

## Current verification and remaining gates

The Phase 10 hardening PR (#64) and Phase 11 packaging PR (#67) are merged.
Their latest hosted workflow runs completed successfully:

- [Phase 10 workflow](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/51608781940): test/wheel matrix and real veraPDF/OCR checks passed, including Linux, Windows and Intel macOS; all jobs completed successfully.
- [Phase 11 workflow](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/51626346298): cross-platform tests, fresh-wheel smoke, browser workflow, real veraPDF and OCR jobs passed.

These results are engineering verification on synthetic and public fixtures.
They do not close the outstanding human and commercial gates: unfamiliar-user
acceptance, screen-reader agreement, buyer interviews, two-release customer
exercise, distribution-specific license review, and maintainer release
authorization. The project is not ready to claim a completed customer pilot or
general PDF/UA conformance.
