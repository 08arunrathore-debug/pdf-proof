# Private pilot runbook

For a short operator checklist, install preflight and synthetic exercise, start
with the [pilot handoff](pilot-handoff.md). This runbook provides the expanded
supervised-session guidance and feedback template.

This is a preparation guide for a supervised, local pilot. PDF Proof is a preview: privacy and accessibility coverage are incomplete, veraPDF is optional and general baseline comparison remains incomplete. Full-scope checks currently exit with code **2**; the explicitly selected native-text-only workflow can return 0 or 1 within its limited scope. Do not use it as the sole basis for approving or blocking a release. The complete export–check–fix–rerun workflow and paid-pilot goals in the build plan have not yet been validated with users.

## Before the session

- Recruit the template developer and release reviewer from each participating team. Agree on two consecutive release exercises, a contact for feedback, and which documents are approved for local use. Start with the synthetic files in this repository.
- Obtain the project source or a wheel from a trusted project maintainer. Use Python 3.11 or newer. Installation requires network access to download dependencies; the inspection itself is local.
- Keep candidate PDFs, terms files and reports in a private working directory. Reports omit local paths by default but contain document fingerprints. Use `--include-input-paths` only when path references are needed, and treat those reports as private. Never include real secrets in filenames. Do not send PDFs, terms, reports, or screenshots to the project team without the owner's explicit agreement.
- Confirm that the reviewer understands that a missing finding is not evidence of removal or accessibility, and that pattern findings are review prompts, not automatic privacy failures.

## Install and run the synthetic exercise

In a terminal in the source directory, create and activate an environment:

**Linux or macOS**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install .
```

Generate the synthetic fixtures and a synthetic terms file, then inspect the defective file:

```sh
python -m spike.fixtures
python -c "from pathlib import Path; Path('synthetic-terms.txt').write_text('SYNTHETIC-ID-4826\n', encoding='utf-8')"
pdfproof check fixtures/defective.pdf --checks privacy,accessibility --terms synthetic-terms.txt --baseline fixtures/approved.pdf --out pilot-defective.json --html pilot-defective.html
```

Open the HTML report locally. Expect a confirmed page-text finding for the synthetic identifier and partial coverage. The page-text finding may have normalized bounds; these locate extracted text and do not prove an overlay. The generated defective fixture also swaps tag order; the experimental comparison against the supplied approved fixture should report a reading-order change. The resolver supports selected nested tags, text arrays, replacement text, tagged images and explicit uniquely invoked form-stream references. It cannot establish general reading-order correctness; see the [Phase 4 coverage and human review procedure](phase-four-accessibility.md).

Run the corrected fixture with the same terms file:

```sh
pdfproof check fixtures/corrected.pdf --checks privacy,accessibility --terms synthetic-terms.txt --baseline fixtures/approved.pdf --out pilot-corrected.json --html pilot-corrected.html
```

Confirm that the known-term page-text finding is absent and that coverage still says partial. Both commands return 2 because inspection is incomplete; in PowerShell, `$LASTEXITCODE` shows the exit status. Record any unexpected finding, missing report, installation problem, or uncertainty. Remove the synthetic output files when finished if they are no longer needed.

## Two-release exercise and optional feedback

For each of two consecutive releases, the reviewer can run the command on an approved local candidate, inspect the report, fix the source where appropriate, export again, and rerun. Use only approved terms files. Record whether the preview helped locate an issue, whether its limitations prevented a decision, installation or runtime problems, and approximate review time. Do not infer precision, false-positive rates, or time saved from a single case.

With explicit participant agreement, share **aggregate counts only** using the template below. Leave fields blank when unavailable. Do not include document names, paths, fingerprints, terms, screenshots, or excerpts. Record objections separately from technical defects and distinguish a reviewer decision from an observed tool result.

```text
Participant code (non-identifying):
OS and version / Python version:
Release exercise: 1 or 2
Documents inspected / completed / partial / failed:
Confirmed term findings / review items:
Reviewer decisions: useful / not useful / undecided (counts):
Approximate review time and how measured:
Installation or runtime issues (no paths or document details):
Coverage gaps or objections:
Would the team run this again? Which check would it pay to keep?
Consent to share these aggregate notes: yes / no
```

Pilot completion, repeat use, purchase interest, reviewer-confirmed precision, and the usability of the full baseline workflow require actual participant evidence. Record the number of documents and the method alongside any rate; do not describe targets as measured outcomes.

## Native-text-only CI exercise

After approving the narrow scope for the pilot, the following command checks only supplied terms in PDFium-extracted native page text. It does not inspect metadata, comments, form fields, replacement text, images, OCR, or accessibility. Image-bearing pages, nested forms, unresolved native-text object mappings, and pages without native text cause incomplete coverage. A `0` is clear only within this scope, `1` means a blocking term match with completed scoped coverage, and `2` means required coverage was incomplete or failed.

```sh
pdfproof check fixtures/defective.pdf --checks privacy --scope native-text --terms synthetic-terms.txt --out native.json --html native.html
```

The synthetic defective fixture returns 1; replace `defective.pdf` with `corrected.pdf` to get 0. Do not treat a scoped pass as proof that sensitive values have been removed from the full PDF. Reports disclose the scope and per-stage coverage.


## Optional OCR and expanded public audit

See the [public corpus audit](public-corpus-audit.md) for exact source revisions,
commands, the distinction between known-term and robustness tests, and remaining
unsupported cases. Local Tesseract/PDFium (or optional Poppler) review can find possible supplied terms
in rendered images; it remains incomplete and does not replace native inspection
or human review. An OCR error must retain existing native findings and exit 2.

The resolver now uses `tag-order-v7`. Baseline owners must re-review and regenerate
older approvals before checking a candidate with them. Verified widget mapping
does not establish correct keyboard tab order or screen-reader behavior.


## Browser workflow

The installed wheel also includes `pdfproof-web`. Start it on the reviewer's
computer and open the printed localhost URL. In **New check**, select the PDF,
choose modules, optionally enter sensitive terms, and select a baseline PDF plus
an existing approval manifest. Select the scope, matching mode and blocking
threshold, then run. Reports open in a separate tab or download as HTML/JSON.
Without a manifest, baseline comparison remains experimental; the UI never
implicitly approves an uploaded PDF. Configure the optional validator at launch
with `--verapdf /path/to/verapdf`.

Uploads are local temporary copies, at most 20 MiB per PDF. Originals are not
modified. The page clears terms and file selections after a completed check;
input copies are removed after processing. Generated reports last until shutdown.
Stop with Ctrl+C when finished, and handle downloaded reports as private files.
Exit 2 and partial coverage must remain visible even when no findings are listed.
An unfamiliar developer still needs to perform the install–check–fix–rerun task
independently; automated smoke tests do not establish that human usability gate.

Use the [acceptance record](pilot-acceptance.md) to record screen-reader, independent
installation, and two-release outcomes. Leave unavailable evidence unverified.
The [hardening evidence](hardening-evidence.md) separates synthetic measurements
from human and customer metrics.

### Nested replacement text validation

Resolver `tag-order-v7` supports text-bearing `/ActualText` spans nested inside
a single MCID, preserving surrounding text and suppressing replaced glyphs.
Whitespace replacement spans and selected image/Form content are supported; ambiguous multi-anchor replacements remain unresolved. Locations
are page/MCID references, not inferred visible rectangles. Re-review approved
baselines and regenerate their approval manifests; older resolver approvals are rejected.

The pinned W3C PDF3 files in the public corpus were checked again: Word resolves
19 blocks, OpenOffice resolves 62 blocks (previously unsupported), and the form
example resolves 33 blocks. These are parser/self-comparison results, not a claim
of screen-reader correctness or general PDF/UA conformance.


## Current pilot verification extension

The resolver is `tag-order-v7`: supported URI/named GoTo link annotation references are
page-verified. Selected parent-MCID forms, replacement wrappers, artifacts and
text/image/vector blocks map the observed licensed reference examples. After human review, regenerate older baseline approvals with
`pdfproof approve-baseline approved.pdf --out approved-v7.json --confirm-approved`.
OCR now defaults to the isolated bundled PDFium renderer; `--ocr-renderer` remains
an optional Poppler override. English and Hindi best models can be provisioned
with `python scripts/prepare_ocr.py --out .venv/ocr-best --languages eng+hin`.
Use `--scope pdfua-machine --checks accessibility --verapdf /path/to/verapdf` for
the declared machine-only gate; full scope still requires review.
See [coverage and evidence](pilot-coverage-completion.md), then record actual
participant observations in [the acceptance record](pilot-acceptance.md).
