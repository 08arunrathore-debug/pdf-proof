"""CLI for the early shared-engine inventory."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from .engine import inspect_file
from .matching import normalize
from .report import render_html
from .verapdf import validate


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pdfproof')
    sub = parser.add_subparsers(dest='command', required=True)
    check = sub.add_parser('check', help='inventory PDFs and record inspection coverage')
    check.add_argument('input', type=Path)
    check.add_argument('--checks', default='privacy,accessibility')
    check.add_argument('--verapdf', type=Path, help='path to veraPDF 1.30.4 executable (PDF/UA-1)')
    check.add_argument('--baseline', type=Path, help='reviewer-approved PDF for experimental reading-order comparison')
    check.add_argument('--terms', type=Path, help='UTF-8 file with one exact term per line')
    check.add_argument('--match', choices=('exact', 'normalized'), default='exact', help='term matching mode')
    check.add_argument('--out', type=Path, required=True, help='JSON output path')
    check.add_argument('--html', type=Path, help='optional offline HTML report path')
    check.add_argument('--timeout', type=float, default=30)
    args = parser.parse_args(argv)
    checks = set(args.checks.split(','))
    if not checks or not checks <= {'privacy', 'accessibility'}:
        parser.error('--checks must contain privacy, accessibility, or both')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.input.is_dir():
        files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() == '.pdf')
    elif args.input.is_file():
        files = [args.input]
    else:
        parser.error('input must be an existing file or directory')
    if not files:
        parser.error('no PDF files found')
    if args.verapdf and 'accessibility' not in checks:
        parser.error('--verapdf requires the accessibility check')
    if args.baseline and 'accessibility' not in checks:
        parser.error('--baseline requires the accessibility check')
    outputs = [args.out] + ([args.html] if args.html else [])
    protected = files + ([args.terms] if args.terms else []) + ([args.baseline] if args.baseline else []) + ([args.verapdf] if args.verapdf else [])
    def same_path(a, b):
        return a.resolve() == b.resolve() or (a.exists() and b.exists() and os.path.samefile(a, b))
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
    documents = [inspect_file(p, checks, terms=terms, match_mode=args.match, baseline=args.baseline, timeout=args.timeout) for p in files]
    for path, document in zip(files, documents):
        if args.verapdf and 'error' not in document:
            status, findings = validate(args.verapdf, path, args.timeout)
            document['verapdf'] = status
            document['findings'].extend(findings)
    report = {'schema_version': '0.1', 'documents': documents}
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

    atomic_write(args.out, json.dumps(report, indent=2) + '\n')
    if args.html:
        atomic_write(args.html, render_html(report))
    # Requested analyzers are incomplete, so strict CI must not pass.
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
