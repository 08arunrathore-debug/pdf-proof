# Private pilot runbook

This is a preparation guide for a supervised, local pilot. PDF Proof is a preview: privacy and accessibility coverage are incomplete, veraPDF and general baseline comparison are not integrated, and every check currently exits with code **2**. Do not use it as the sole basis for approving or blocking a release. The full export–check–fix–rerun workflow and paid-pilot goals in the build plan have not yet been validated with users.

## Before the session

- Recruit the template developer and release reviewer from each participating team. Agree on two consecutive release exercises, a contact for feedback, and which documents are approved for local use. Start with the synthetic files in this repository.
- Obtain the project source or a wheel from a trusted project maintainer. Use Python 3.11 or newer. Installation requires network access to download dependencies; the inspection itself is local.
- Keep candidate PDFs, terms files and reports in a private working directory. Reports contain document paths and fingerprints. Never include real secrets in filenames. Do not send PDFs, terms, reports, or screenshots to the project team without the owner's explicit agreement.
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

Open the HTML report locally. Expect a confirmed page-text finding for the synthetic identifier and partial coverage. The page-text finding may have normalized bounds; these locate extracted text and do not prove an overlay. The generated defective fixture also swaps tag order; the experimental comparison against the supplied approved fixture should report a reading-order change. This resolver handles only simple flat tagged structures and cannot establish general reading-order correctness.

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
