# Pilot acceptance record

Status: **NOT RUN**. This is a blank collection form, not participant evidence.
Keep document-specific evidence locally; share only explicitly approved aggregate
notes. Do not enter sensitive terms, document excerpts, filenames or paths here.
Use participant codes rather than personal/customer names in shared records.

## A. Human reading-order agreement — Phase 4

- Reviewer code and review date: NOT RECORDED
- OS/version, PDF reader/version, screen reader/version: NOT RECORDED
- Approved synthetic example spoken sequence: NOT OBSERVED
- Swapped synthetic example spoken sequence: NOT OBSERVED
- Corrected synthetic example spoken sequence: NOT OBSERVED
- Expected: approved/corrected say First paragraph then Second paragraph;
  swapped reverses those paragraphs, with identical visual rendering.
- Agreement / disagreement / unresolved, and rationale: NOT RECORDED
- Any synthetic reproduction added for disagreement: NOT RECORDED

Follow the [Phase 4 procedure](phase-four-accessibility.md). A reader ignoring
synthetic tags is unresolved, not agreement. Do not replace this exercise with
PDF text extraction or simulated screen-reader results.

## B. Independent installation — Phase 5

Ask an unfamiliar developer to use only the
[installation handoff](phase-five-integration.md), without editing Python:

- Participant code, date, OS/Python versions: NOT RECORDED
- Wheel installed and local page opened independently: NOT OBSERVED
- Defective export inspected; masked leak and order change located: NOT OBSERVED
- Corrected export rerun; seeded findings absent: NOT OBSERVED
- Native-text policy blocks defective (1), accepts corrected (0): NOT OBSERVED
- Participant understands incomplete full scope (2): NOT OBSERVED
- Reports downloaded and navigation used: NOT OBSERVED
- Help needed, errors, or ambiguity: NOT RECORDED
- Accepted / rejected / unresolved, and rationale: NOT RECORDED

Automated Windows/Linux installation is supporting engineering evidence, not a
completed unfamiliar-developer walkthrough.

## C. Two consecutive releases — Phase 6

Repeat for release exercises 1 and 2 on the reviewer's own machine:

| Observation | Exercise 1 | Exercise 2 |
|---|---|---|
| Participant code, date, OS/Python | NOT RECORDED | NOT RECORDED |
| Approved local documents checked | NOT OBSERVED | NOT OBSERVED |
| Completed / partial / failed counts | NOT OBSERVED | NOT OBSERVED |
| Confirmed findings / review item counts | NOT OBSERVED | NOT OBSERVED |
| Reviewer useful / not useful / undecided counts | NOT OBSERVED | NOT OBSERVED |
| Review time and measurement method | NOT MEASURED | NOT MEASURED |
| Install/runtime defects (sanitized) | NOT RECORDED | NOT RECORDED |
| Objections separate from defects | NOT RECORDED | NOT RECORDED |
| Independent fix–export–rerun completed | NOT OBSERVED | NOT OBSERVED |
| Consent to share aggregate notes | NOT GIVEN | NOT GIVEN |

Repeat use by one team: NOT VERIFIED.
Module the participant would pay to retain: NOT RECORDED.
Paid-pilot commitment: NOT VERIFIED.
Buyer interview target (five teams) and two pilot participants: NOT VERIFIED.

No outreach or customer communication is performed automatically. The current
project LICENSE is PolyForm Noncommercial 1.0.0; commercial licensing terms and
paid-pilot arrangements must be addressed by the project owner.

## D. Release readiness — Phase 7

- Recurring pilot defects resolved with regressions: PENDING PILOT
- Real-world false blocks / precision and corpus size: NOT MEASURED
- Synthetic per-rule counts and runtime: see [engineering evidence](hardening-evidence.md)
- Distribution-specific native library/license audit: PENDING DISTRIBUTION CHOICE
- Human gates A–C satisfied with evidence: PENDING
- Maintainer authorizes a release: NOT GIVEN

A wheel build and fixture pass do not complete these human gates. Do not publish
or merge solely because this form exists. Record actual results before changing
status; keep unsupported cases visible.
