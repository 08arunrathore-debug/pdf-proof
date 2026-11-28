"""CLI for the early shared-engine inventory."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from .engine import inspect_file
from .matching import normalize


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pdfproof')
    sub = parser.add_subparsers(dest='command', required=True)
    check = sub.add_parser('check', help='inventory PDFs and record inspection coverage')
    check.add_argument('input', type=Path)
    check.add_argument('--checks', default='privacy,accessibility')
    check.add_argument('--terms', type=Path, help='UTF-8 file with one exact term per line')
    check.add_argument('--match', choices=('exact', 'normalized'), default='exact', help='term matching mode')
    check.add_argument('--out', type=Path, required=True, help='JSON output path')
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
    # Never replace an input document, even when the output has a misleading suffix.
    if any(args.out.resolve() == p.resolve() or (args.out.exists() and os.path.samefile(args.out, p)) for p in files):
        parser.error('output must not overwrite an input file')
    terms = []
    if args.terms:
        if args.out.resolve() == args.terms.resolve() or (args.out.exists() and args.terms.exists() and os.path.samefile(args.out, args.terms)):
            parser.error('output must not overwrite the terms file')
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
    documents = [inspect_file(p, checks, terms=terms, match_mode=args.match, timeout=args.timeout) for p in files]
    report = {'schema_version': '0.1', 'documents': documents}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=args.out.parent,
                                         prefix='.pdfproof-', delete=False) as temp:
            temp_name = temp.name
            json.dump(report, temp, indent=2)
            temp.write('\n')
        os.replace(temp_name, args.out)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
    # Requested analyzers are incomplete, so strict CI must not pass.
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
