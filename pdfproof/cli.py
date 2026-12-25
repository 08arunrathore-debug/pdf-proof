"""CLI for the early shared-engine inventory."""
import argparse
import json
import math
import os
from pathlib import Path
import tempfile
from time import perf_counter

from .engine import inspect_file
from .matching import normalize
from .report import render_html
from .verapdf import validate
from .policy import evaluate, exit_code
from .integrity import unchanged
from .coverage import PROFILES, apply_profile
from . import doctor as diagnostics


def atomic_write(destination, content):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=destination.parent,
                                         prefix='.pdfproof-', delete=False) as temp:
            temp_name = temp.name
            temp.write(content)
        os.replace(temp_name, destination)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def same_path(a, b):
    return a.resolve() == b.resolve() or (a.exists() and b.exists() and os.path.samefile(a, b))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pdfproof')
    sub = parser.add_subparsers(dest='command', required=True)
    check = sub.add_parser('check', help='inventory PDFs and record inspection coverage')
    check.add_argument('input', type=Path)
    check.add_argument('--scope', choices=('full', 'native-text', 'pdfua-machine'), default='full', help='declared inspection scope')
    check.add_argument('--checks', default=None)
    check.add_argument('--profile', choices=tuple(PROFILES), help='explicit versioned inspection profile')
    check.add_argument('--ocr', type=Path, help='optional local Tesseract executable for rendered-page review')
    check.add_argument('--ocr-renderer', type=Path, help='optional local pdftoppm override (default: isolated bundled PDFium)')
    check.add_argument('--ocr-languages', default='eng', help='local Tesseract languages, e.g. eng+hin')
    check.add_argument('--ocr-orientations', choices=['upright', 'quarter-turns'], default='upright',
                       help='Optional bounded four-orientation OCR; increases work within the same deadline')
    check.add_argument('--ocr-data', type=Path, help='local tessdata directory; supports tessdata_best models')
    check.add_argument('--verapdf', type=Path, help='path to veraPDF 1.30.4 executable (PDF/UA-1)')
    check.add_argument('--baseline-approval', type=Path, help='approval manifest for the baseline PDF')
    check.add_argument('--baseline', type=Path, help='reviewer-approved PDF for experimental reading-order comparison')
    check.add_argument('--terms', type=Path, help='UTF-8 file with one exact term per line')
    check.add_argument('--match', choices=('exact', 'normalized'), default='exact', help='term matching mode')
    check.add_argument('--out', type=Path, required=True, help='JSON output path')
    check.add_argument('--html', type=Path, help='optional offline HTML report path')
    check.add_argument('--include-input-paths', action='store_true',
                       help='include local source paths in reports (avoid when sharing reports)')
    check.add_argument('--fail-on', choices=('info', 'low', 'medium', 'high', 'critical'), default='high', help='blocking severity threshold')
    check.add_argument('--timeout', type=float, default=30)
    approve = sub.add_parser('approve-baseline', help='record explicit approval of a supported baseline')
    approve.add_argument('input', type=Path)
    approve.add_argument('--out', required=True, type=Path)
    approve.add_argument('--confirm-approved', required=True, action='store_true')
    approve.add_argument('--timeout', type=float, default=30)
    doctor = sub.add_parser('doctor', help='check local runtime and optional validator/OCR readiness')
    doctor.add_argument('--verapdf', type=Path, help='local veraPDF 1.30.4 executable')
    doctor.add_argument('--ocr', type=Path, help='local Tesseract 5+ executable')
    doctor.add_argument('--ocr-data', type=Path, help='local tessdata directory to inspect')
    doctor.add_argument('--ocr-languages', default='eng', help='requested local OCR languages, e.g. eng+hin')
    doctor.add_argument('--timeout', type=int, default=10, help='per-tool version check timeout (1–60 seconds)')
    doctor.add_argument('--json', action='store_true', help='print a versioned machine-readable summary')
    args = parser.parse_args(argv)
    if args.command == 'doctor':
        try:
            report = diagnostics.inspect(verapdf=args.verapdf, ocr=args.ocr,
                                         ocr_data=args.ocr_data,
                                         ocr_languages=args.ocr_languages,
                                         timeout=args.timeout)
        except ValueError as error:
            parser.error(str(error))
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(diagnostics.format_text(report), end='')
        return diagnostics.exit_code(report)
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 86400:
        parser.error('--timeout must be greater than zero and at most 86400 seconds')
    if args.command == 'approve-baseline':
        if not args.input.is_file() or same_path(args.input, args.out):
            parser.error('baseline input or output is invalid')
        inspected = inspect_file(args.input, {'accessibility'}, baseline=args.input, timeout=args.timeout)
        if inspected.get('reading_order', {}).get('status') != 'compared' or not unchanged(args.input, inspected.get('sha256', '')):
            parser.exit(2, 'Baseline could not be inspected reliably; approval was not saved.\n')
        manifest = {'schema_version': 1, 'resolver': 'tag-order-v7', 'sha256': inspected['sha256']}
        try:
            atomic_write(args.out, json.dumps(manifest, indent=2) + '\n')
        except OSError:
            parser.exit(2, 'Unable to write output.\n')
        return 0
    if args.profile:
        expected = set(PROFILES[args.profile])
        if args.checks and set(args.checks.split(',')) != expected:
            parser.error('--checks must match the selected profile modules')
        if args.scope != 'full' and args.scope != args.profile:
            parser.error('--scope conflicts with the selected profile')
        args.checks = ','.join(sorted(expected))
        args.scope = args.profile if args.profile in ('native-text', 'standard-privacy') else 'full'
        if args.profile in ('native-text', 'standard-privacy', 'extended-privacy', 'ocr-assisted') and not args.terms:
            parser.error('selected profile requires a terms file')
        if args.profile == 'ocr-assisted' and not args.ocr:
            parser.error('ocr-assisted profile requires --ocr')
        if args.profile == 'pdfua-machine' and (not args.verapdf or args.baseline):
            parser.error('pdfua-machine requires --verapdf and no baseline')
        if args.profile == 'tagged-order' and not (args.baseline and args.baseline_approval):
            parser.error('tagged-order requires an approved baseline and approval manifest')
    checks = set((args.checks or 'privacy,accessibility').split(','))
    if not checks or not checks <= {'privacy', 'accessibility'}:
        parser.error('--checks must contain privacy, accessibility, or both')
    if args.input.is_dir():
        files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() == '.pdf')
    elif args.input.is_file():
        files = [args.input]
    else:
        parser.error('input must be an existing file or directory')
    if not files:
        parser.error('no PDF files found')
    if args.scope == 'native-text' and (checks != {'privacy'} or not args.terms):
        parser.error('native-text scope requires privacy only and a terms file')
    if args.scope == 'pdfua-machine' and (checks != {'accessibility'} or not args.verapdf or args.baseline):
        parser.error('pdfua-machine scope requires accessibility only, veraPDF, and no baseline')
    if args.ocr and ('privacy' not in checks or args.scope == 'native-text'):
        parser.error('--ocr requires privacy in full scope')
    if args.ocr_renderer and not args.ocr:
        parser.error('--ocr-renderer requires --ocr')
    if (args.ocr_data or args.ocr_languages != 'eng' or args.ocr_orientations != 'upright') and not args.ocr:
        parser.error('--ocr-data and --ocr-languages require --ocr')
    if args.baseline_approval and not args.baseline:
        parser.error('--baseline-approval requires --baseline')
    if args.verapdf and 'accessibility' not in checks:
        parser.error('--verapdf requires the accessibility check')
    if args.baseline and 'accessibility' not in checks:
        parser.error('--baseline requires the accessibility check')
    outputs = [args.out] + ([args.html] if args.html else [])
    protected = ([args.ocr] if args.ocr else []) + ([args.ocr_renderer] if args.ocr_renderer else []) + files + ([args.terms] if args.terms else []) + ([args.baseline] if args.baseline else []) + ([args.verapdf] if args.verapdf else []) + ([args.baseline_approval] if args.baseline_approval else [])
    if args.ocr_data:
        protected += list(args.ocr_data.glob('*.traineddata'))
        if any(output.resolve().is_relative_to(args.ocr_data.resolve()) for output in outputs):
            parser.error('outputs must be outside the OCR model directory')
    if any(same_path(output, item) for output in outputs for item in protected):
        parser.error('output must not overwrite an input or terms file')
    if args.html and same_path(args.out, args.html):
        parser.error('JSON and HTML outputs must be different files')
    terms = []
    if args.terms:
        if 'privacy' not in checks:
            parser.error('--terms requires the privacy check')
        try:
            if args.terms.stat().st_size > 1024 * 1024:
                parser.error('terms file exceeds the 1 MiB limit')
            terms = list(dict.fromkeys(line for line in args.terms.read_text(encoding='utf-8').splitlines() if line))
        except (OSError, UnicodeError):
            parser.error('unable to read the UTF-8 terms file')
        if len(terms) > 1000:
            parser.error('terms file exceeds the 1000-term limit')
        if args.match == 'normalized' and any(not normalize(term) for term in terms):
            parser.error('normalized terms must contain non-whitespace characters')
        if not terms:
            parser.error('terms file must contain at least one nonempty term')
    approval_hash = None
    if args.baseline_approval:
        try:
            if args.baseline_approval.stat().st_size > 16384:
                raise ValueError('approval too large')
            approval = json.loads(args.baseline_approval.read_text(encoding='utf-8'))
            approval_hash = approval['sha256']
            if (approval.get('schema_version') != 1 or approval.get('resolver') != 'tag-order-v7'
                    or not isinstance(approval_hash, str) or len(approval_hash) != 64
                    or any(c not in '0123456789abcdef' for c in approval_hash)):
                raise ValueError('invalid approval')
        except (OSError, UnicodeError, ValueError, KeyError, TypeError):
            parser.error('baseline approval is unreadable or incompatible')
    ocr_options = {'ocr': args.ocr, 'ocr_renderer': args.ocr_renderer,
                   'ocr_languages': args.ocr_languages, 'ocr_data': args.ocr_data,
                   'ocr_orientations': args.ocr_orientations} if args.ocr else {}
    documents = []
    durations = []
    for p in files:
        started = perf_counter()
        documents.append(inspect_file(p, checks, terms=terms, match_mode=args.match, baseline=args.baseline, scope=args.scope, timeout=args.timeout, **ocr_options))
        durations.append(perf_counter() - started)
    if approval_hash is not None:
        for document in documents:
            order = document.get('reading_order', {})
            if not unchanged(args.baseline, approval_hash):
                order['status'] = 'baseline_approval_mismatch'
                order['sequence'] = None
                document['findings'] = [f for f in document['findings'] if f.get('rule_id') not in ('A11Y-ORDER-001', 'A11Y-ORDER-002')]
                if 'stages' in document['coverage']['accessibility']:
                    document['coverage']['accessibility']['stages']['reading_order'] = {'status': 'failed', 'reason': 'baseline_approval_mismatch'}
            elif order.get('status') == 'compared':
                order['approval'] = 'verified'
    for document_index, (path, document) in enumerate(zip(files, documents)):
        if args.verapdf and 'error' not in document:
            started = perf_counter()
            status, findings = validate(args.verapdf, path, args.timeout)
            elapsed = perf_counter() - started
            durations[document_index] += elapsed
            document.setdefault('stage_timings', {})['verapdf'] = elapsed
            document['verapdf'] = status
            document['coverage']['accessibility']['stages']['verapdf'] = {'status': status['status'], 'reason': status.get('reason', 'machine_validation_completed')}
            document['findings'].extend(findings)
        if args.scope == 'pdfua-machine':
            coverage = document['coverage']['accessibility']
            coverage['scope'] = 'pdfua1_machine_rules_only'
            stages = coverage.setdefault('stages', {})
            stages['reading_order'] = {'status': 'skipped', 'reason': 'outside_selected_scope'}
            if 'error' in document:
                stages['verapdf'] = {'status': 'failed', 'reason': document['error']}
            required = stages['verapdf']
            coverage['status'] = 'completed' if required['status'] == 'completed' else 'failed'
            coverage['reason'] = ('pdfua1_machine_rules_completed' if coverage['status'] == 'completed'
                                  else required['reason'])
    for path, document in zip(files, documents):
        if 'sha256' in document and not unchanged(path, document['sha256']):
            document['error'] = 'input_changed_or_unavailable'
            for coverage in document['coverage'].values():
                if coverage['status'] != 'skipped':
                    coverage['status'] = 'failed'
                    coverage['reason'] = 'input_changed_or_unavailable'
    # Exported reports omit local paths by default. When explicitly requested,
    # retain the existing guard that redacts any supplied terms from a path.
    for index, document in enumerate(documents, 1):
        if not args.include_input_paths:
            document['file'] = f'Document {index}'
            continue
        path_text = normalize(document['file']) if args.match == 'normalized' else document['file']
        if any((normalize(term) if args.match == 'normalized' else term) in path_text for term in terms):
            document['file'] = f'[redacted document {index}]'
    if args.profile:
        for document, duration in zip(documents, durations):
            apply_profile(document, args.profile, duration)
    # Worker timings are internal observations. Explicit profiles expose them
    # through inspection.stages; report schema 0.2 retains the legacy shape.
    for document in documents:
        document.pop('stage_timings', None)
        document.pop('stage_observations', None)
    report = {'schema_version': '0.3' if args.profile else '0.2', 'documents': documents,
              'policy': evaluate(documents, args.fail_on)}
    json_output = json.dumps(report, indent=2, ensure_ascii=False) + '\n'
    html_output = render_html(report) if args.html else None
    # A term may collide with report boilerplate or an escaped string. Fail closed.
    if any(term in output for term in terms for output in (json_output, html_output or '')):
        parser.exit(2, 'Report withheld because it could disclose a supplied term.\n')
    try:
        atomic_write(args.out, json_output)
        if args.html:
            atomic_write(args.html, html_output)
    except OSError:
        parser.exit(2, 'Unable to write output.\n')
    return exit_code(report['policy'])


if __name__ == '__main__':
    raise SystemExit(main())
