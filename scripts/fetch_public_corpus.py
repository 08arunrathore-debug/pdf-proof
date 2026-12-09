"""Download pinned public PDFs without executing any upstream code.

Third-party documents are deliberately untracked. The lock records exact source
revisions, SHA-256s, and optional upstream term sets. Existing PDFs are reused by
hash, regardless of filename. Run audit_public_corpus.py on the output manifest.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request

MAX_PDF = 100 * 1024 * 1024


def fetch_bytes(url, maximum):
    if not url.startswith('https://'):
        raise ValueError('HTTPS required')
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError('download size limit')
    return data


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    temporary.replace(path)


def fetch(row, out, existing):
    row = dict(row)
    try:
        target = existing.get(row['sha256']) or out / (row['sha256'] + '.pdf')
        row['reused'] = target.exists()
        data = target.read_bytes() if target.exists() else fetch_bytes(row['url'], MAX_PDF)
        if len(data) > MAX_PDF or hashlib.sha256(data).hexdigest() != row['sha256']:
            raise ValueError('PDF size or hash mismatch')
        if not target.exists():
            save(target, data)
        row['local_path'] = str(target)
        if row.get('terms_url'):
            terms_file = out / (row['sha256'] + '.terms.txt')
            terms = json.loads(fetch_bytes(row['terms_url'], 1024 * 1024))['terms']
            if (not isinstance(terms, list) or not 0 < len(terms) <= 1000 or
                    any(not isinstance(t, str) or not t or '\n' in t or '\r' in t for t in terms)):
                raise ValueError('invalid term set')
            data = ('\n'.join(terms) + '\n').encode('utf-8')
            if hashlib.sha256(data).hexdigest() != row['terms_sha256']:
                raise ValueError('term set hash mismatch')
            # Different upstream variants can use identical PDFs with different
            # term sets, so term files are keyed by their own content hash.
            terms_file = out / (row['terms_sha256'] + '.terms.txt')
            save(terms_file, data)
            row['terms_file'] = str(terms_file)
        if row.get('ground_truth_url'):
            data = fetch_bytes(row['ground_truth_url'], 2 * 1024 * 1024)
            if hashlib.sha256(data).hexdigest() != row['ground_truth_sha256']:
                raise ValueError('ground truth hash mismatch')
            ground_truth = out / (row['ground_truth_sha256'] + '.gt.json')
            save(ground_truth, data)
            row['ground_truth_file'] = str(ground_truth)
        row['download'] = 'ok'
    except Exception as error:
        row.update(download='failed', error=type(error).__name__)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lock', type=Path, default=Path('tests/corpus/public-sources.json'))
    parser.add_argument('--out', type=Path, default=Path('tests/public-corpus'))
    parser.add_argument('--existing', type=Path, default=Path('tests/test_docs'))
    parser.add_argument('--workers', type=int, default=6, choices=range(1, 13))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    existing = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in args.existing.rglob('*.pdf')}
    rows = json.loads(args.lock.read_text(encoding='utf-8'))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda r: fetch(r, args.out, existing), rows))
    (args.out / 'manifest.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    print(f"{sum(r['download'] == 'ok' for r in results)}/{len(results)} source PDFs available")


if __name__ == '__main__':
    main()
