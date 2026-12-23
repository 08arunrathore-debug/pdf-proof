# Phase 9 · Local batch workflow

## Delivered behavior

The loopback-only UI now selects one of seven existing inspection profiles or
keeps the prior custom checks/scope controls. The selector is driven by the
canonical `pdfproof.coverage.PROFILES` definitions returned by the server.
veraPDF and OCR profiles are disabled when the relevant local executable is not
available. A caller cannot request an unconfigured OCR language or profile
module combination through the job API.

Select or drop up to 20 PDFs (20 MiB each). The server runs at most one CLI
worker at a time. Each document receives its own sanitized result, exit code,
coverage and report URLs. One malformed PDF does not stop later inputs. The UI
shows per-document state and summary, filters completed outcomes, and can retry
failed or cancelled documents. It retains local file selections for a deliberate
rerun but clears the sensitive terms after each batch; terms must be re-entered
before retry. Candidate filenames are displayed only in the browser and do not
enter exported reports.

The worker runs asynchronously, with a 100-second bound per document. Cancel
stops the active CLI process tree, skips remaining files, removes temporary
input/report data, and withholds partial report downloads. Completed reports
remain available. Server shutdown cancels and joins the worker before its
private workspace is removed. A lost browser connection is not presented as a
successful cancellation; the page warns that the user should reconnect or stop
the local server. Reports are available until server shutdown, subject to the
existing 50-report/session cap.

The results list distinguishes complete/clear, blocking, incomplete, failed,
and cancelled/not-started files. Exit 2 remains dominant for incomplete or
failed coverage. Review findings are labeled separately from confirmed matches;
they are never automatically treated as clean. The app provides keyboard focus,
labels, status announcements, a findings filter, drag/drop and file picker,
new-tab HTML reports, HTML/JSON downloads, larger-text and higher-contrast
preferences, reduced-motion support and responsive layouts.

## Verification

`scripts/test_web_browser.py` uses local synthetic files and Chromium at 1200 ×
900 and 390 × 844. It checks clear, blocking, image-only/incomplete and malformed
outcomes; the native-text profile; keyboard focus; filtering; masked report
exports; drag/drop reruns; a real subprocess cancellation control; retry; mobile
overflow; forced-colors visibility; and unchanged input hashes. A deliberately
controlled slow subprocess is used only to make cancellation deterministic; the
retry and other inspection outcomes use the real CLI. Browser requests are
restricted to the loopback app. Automated browser checks do not certify WCAG
conformance or replace screen-reader review.

`tests/test_web_jobs.py` covers the seven profile contracts, language allowlists,
real mixed-document batches, result/exit semantics, private temporary cleanup,
origin/token protections, cancellation of the CLI and descendant process,
report withholding during cancellation, shutdown, report limits and cleanup
failures. Existing synchronous `/api/check` remains available for compatibility;
the browser UI uses the asynchronous `/api/jobs` endpoints.

Run locally after installing the optional browser extra and Chromium:

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
python scripts/test_web_browser.py --out browser-evidence.json
python -m pytest -q
```

CI has a separate Linux Chromium workflow job; the core dependency set and
Windows/macOS test matrix do not require Playwright. The current stage reports
only document-level progress because the CLI does not emit trustworthy page
progress. Per-page previews/navigation and coordinates remain unimplemented;
no misleading page-level progress is synthesized. Human accessibility review,
operational testing on customer documents and unfamiliar-user acceptance remain
human tasks.

The final configured local run completed **336 tests, zero skips, 125.23 seconds**
with the pinned veraPDF corpus and English/Hindi OCR configured. The standard
unconfigured run had five optional-integration skips; those five cases were
executed in the configured run. The independent browser script passed at both
viewports, and the rebuilt wheel installed in a clean environment and passed
source parity, installed CLI checks and both synchronous and asynchronous
installed UI report checks. Hosted Windows/macOS CI is still required to confirm
this new frontend backend on those operating systems.
