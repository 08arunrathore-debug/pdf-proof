# Phase 11 · Packaging and release handoff

## Supported install path

The validated distribution format remains the Python wheel. It installs the
core Python package and native PDF libraries through pip; it does not bundle
Tesseract, OCR model files, Java or veraPDF. Those optional tools are explicit
local dependencies and are not downloaded during checking. The current project
distribution name remains `pdf-proof-spike`; renaming the published package is
not included in this checkpoint.

Linux and macOS:

```sh
python3 -m venv pdfproof-env
./pdfproof-env/bin/python -m pip install /path/to/pdf_proof_spike-0.1.0-py3-none-any.whl
./pdfproof-env/bin/pdfproof doctor
./pdfproof-env/bin/pdfproof-web
```

Windows PowerShell:

```powershell
py -3 -m venv pdfproof-env
.\pdfproof-env\Scripts\python.exe -m pip install C:\path\pdf_proof_spike-0.1.0-py3-none-any.whl
.\pdfproof-env\Scripts\pdfproof.exe doctor
.\pdfproof-env\Scripts\pdfproof-web.exe
```

Keep the terminal open and use the printed loopback URL. Checking without OCR or
veraPDF needs only the wheel and its pip-installed runtime dependencies. To
enable an optional integration, install it locally, install its license/notice
files where required, and pass its executable/data paths to `pdfproof-web` or
`pdfproof check`. `pdfproof doctor` performs local version and model checks
without opening documents or making network requests.

## Readiness evidence

The new `pdfproof doctor` command checks Python 3.11+, installed pikepdf and
pypdfium2, and (when explicitly supplied) local veraPDF/Tesseract versions and
OCR model file presence (nonempty files). This is not a model hash or inference
check. Core versions are installed distribution metadata, not native import
verification. The command performs no PDF access and no network requests.
Machine-readable output uses schema 1.0, omits executable/model paths and keeps
missing optional integrations separate from core installation failure.


The workflow's Python matrix exercises wheel build/install, CLI and browser API
smoke on Linux, Windows and Intel macOS with Python 3.11 and 3.13. Separate
real-tool jobs install pinned veraPDF and Tesseract/model files and run the PDF/UA
corpus and OCR tests on all three operating systems. A separate Chromium job
runs desktop and mobile synthetic UI interactions on Linux. These checks verify
this repository's wheel and command behavior; they do not imply a native desktop
installer or a public package release.

The cross-platform test matrix exercises the CLI doctor and clean-wheel
workflow. The local doctor unit suite verifies sanitized versions, missing and
timeout states, OCR language models and JSON output. Optional OCR provisioning uses the source-locked model hashes. A
transient HTTP 429 while provisioning Tesseract models is retried with a finite
backoff. The setup honors numeric and HTTP-date `Retry-After` values without
shortening the provider delay, within a bounded total wait budget. Permanent HTTP
failures, TLS validation errors, and model hash/size mismatches still fail closed. See `tests/test_prepare_ocr.py` for the retry and
integrity controls.

## Standalone installer decision

No PyInstaller executable or native installer is produced here. PyInstaller
builds a platform-specific bundle, so each target OS needs its own build and
verification environment; it can collect Python dependencies and explicit data
files, but that does not provide the separately installed Java/veraPDF,
Tesseract or model data by itself. See the [official operating-mode and
distribution documentation](https://pyinstaller.org/en/stable/operating-mode.html).
The wheel already passes clean-environment checks across the supported
OS/Python matrix. Bundling the external tools and models would require separate
native-library and license/notice review, so no standalone installer is
introduced until those distribution obligations are settled.
The existing offline-first wheel is the reviewed pilot format; no package or
release was published.

## Human and release gates

The wheel's clean installation does not count as a customer installation or
unfamiliar-user acceptance. A maintainer must still decide the future public
package name, complete distribution-specific notice review before any binary
bundle, run independent customer exports and obtain human acceptance. No release
or installer publication is authorized by this work.

## Local verification

On the Phase 11 branch after honoring both Retry-After formats, the configured
full suite passed **486 tests with zero skips**, including the pinned validator
corpus and English/Hindi OCR. The retry suite includes provider HTTP-date
responses and bounded defer behavior. Eight
doctor unit tests cover core readiness, missing/incompatible tools, timeout,
sanitized versions, model availability and invalid settings. The rebuilt wheel
passed source parity plus installed CLI and sync/async web checks; its installed
`pdfproof doctor --json` returned schema 1.0 and a ready core environment.
These historical local Linux results describe the pre-integration Phase 11
branch. The reconciled revision adds eleven regression cases, including exact
validator product/version matching and empty model rejection. The configured
real validator and OCR tests now also verify the doctor with their provisioned
executables and models. The reconciled revision must pass its hosted matrix.
