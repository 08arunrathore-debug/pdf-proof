"""CLI for the early shared-engine inventory."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from .engine import inspect_file


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pdfproof')
    sub = parser.add_subparsers(dest='command', required=True)
    check = sub.add_parser('check', help='inventory PDFs and record inspection coverage')
    check.add_argument('input', type=Path)
    check.add_argument('--checks', default='privacy,accessibility')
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
    documents = [inspect_file(p, checks, timeout=args.timeout) for p in files]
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
