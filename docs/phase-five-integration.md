# Phase 5: usability and integration

Engineering scope: local HTML/JSON reports, independent modules, policy thresholds,
explicit baseline approval, documented installation and fresh Windows/Linux installs.
The browser interface also supports PDF selection and real local checks. The
independent unfamiliar-developer acceptance gate is still pending; do not count
an automated install as a participant completing the workflow.

## Install without modifying Python

Use Python 3.11+ and a maintainer-provided `pdf_proof_spike-0.1.0-py3-none-any.whl`.
The wheel is built for review; no public release is implied. Install downloads its
Python dependencies. Once installed, checks themselves need no network access.

Linux/macOS:

```sh
python3 -m venv pdfproof-env
./pdfproof-env/bin/python -m pip install /path/to/pdf_proof_spike-0.1.0-py3-none-any.whl
./pdfproof-env/bin/pdfproof-web
```

Windows PowerShell (activation is not required):

```powershell
py -3 -m venv pdfproof-env
.\pdfproof-env\Scripts\python.exe -m pip install C:\path\pdf_proof_spike-0.1.0-py3-none-any.whl
.\pdfproof-env\Scripts\pdfproof-web.exe
```

Open the printed localhost URL and keep the terminal running. If the browser says
the local server is offline, restart the command with the same port (for example
`--port 41309`) and reload the page. A saved browser tab does not keep the Python
server alive. Stopping/restarting clears report links; rerun the check to regenerate.

Use **New check** to select an approved local PDF. Choose privacy, accessibility
or both. Terms, baseline and its existing approval manifest are optional. A baseline
without an approval manifest is experimental, and uploading it never grants approval.
Reports display scope, stage coverage, findings and policy. Full scope returns 2;
for the synthetic privacy-only native-text exercise, defective returns 1 and
corrected returns 0 at the default high threshold. Higher thresholds can allow
findings below the selected severity; always review the finding count as well.

For CLI examples, the coverage matrix, CI job and sanitized JSON/HTML reference,
see the [README](../README.md). For the baseline review workflow and two-release
exercise, see the [pilot runbook](private-pilot.md).

## Dependency inventory

| Component | Purpose | Version/license metadata |
|---|---|---|
| Python | Runtime, localhost server and CLI | 3.11+, Python distribution license |
| pikepdf | PDF structure/object parsing | 10.18.3, MPL-2.0 |
| pypdfium2 / PDFium | Native text and geometry | 5.15.2, BSD-3-Clause / Apache-2.0 and bundled dependency notices |
| Pillow | Transitive pikepdf dependency | Resolved by pip; installed metadata lists its license and bundled notices |
| lxml | Transitive pikepdf dependency | Resolved by pip; BSD-3-Clause plus distribution notices |
| packaging | Transitive dependency | Resolved by pip; Apache-2.0 OR BSD-2-Clause |
| veraPDF | Optional separate PDF/UA-1 machine validator | Pinned 1.30.4; install separately with its supplied notices and Java |

The direct versions above come from project requirements and installed distribution
metadata. Transitive versions vary by Python/platform; the fresh-wheel log records
what was actually installed. Preserve each upstream distribution's license/notice
files when redistributing dependencies. pikepdf wheels include a third-party
license mapping; pypdfium2 wheels include PDFium/build dependency notices. These
summaries are not replacements for those files or a completed release license audit.
PDF Proof's wheel depends on these distributions; it does not bundle veraPDF.

To inspect the actual installation:

```sh
python -m pip show pikepdf pypdfium2 Pillow lxml packaging
python -m pip freeze
```

The wheel retains PDF Proof's LICENSE and NOTICE. Any later standalone installer
or executable needs a separate audit of the libraries it bundles (Phase 7).

## Recorded verification

At frontend commit `65b64ec`, [PR workflow 47846283304](https://github.com/08arunrathore-debug/pdf-proof/actions/runs/47846283304)
completed the full tests, wheel build and fresh-environment CLI/web smoke on
Windows and Linux with Python 3.11/3.13, and macOS with Python 3.11. The macOS 3.13
job was queued when checked. All three real-veraPDF jobs passed. This records a
specific run, not a claim about subsequent commits.

The installed-wheel smoke also compares scoped JSON and HTML with the checked-in
sanitized reference. Only document reference and file hash are normalized; coverage,
policy, findings and the remaining report content must match. It tests installed
commands outside the checkout, including a real HTTP upload and masked downloads.

Human acceptance remains: ask an unfamiliar developer to install the supplied
wheel, reproduce the defective/corrected demo, configure a scoped block and explain
why partial coverage is not a pass. Record OS/Python versions, observed results,
uncertainties and failures. No participant walkthrough is claimed here.
