"""Check pinned PDF/UA-1 fixtures against real XML and reviewed rule identities.

Run with python -m scripts.verify_verapdf_corpus. No downloads, PDF writes, or
observed-result-derived expectations. Raw filename disagreement remains visible.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from pdfproof.verapdf import parse_report, VERSION, MAX_REPORT


def expectation(row, lock):
    match = re.search(r'/([\d.-]+)-t(\d+)-(pass|fail)-', row['source_path'])
    if match is None:
        raise ValueError('Unrecognized fixture identity')
    clause, test, outcome = match.groups()
    filename_rule = f"veraPDF:{clause.replace('-', '.')}:{int(test)}"
    target = dict(filename_rule=filename_rule, rule=filename_rule,
                  expected_failure=outcome == 'fail', basis='filename')
    entries = {entry['source_path']: entry for entry in lock['entries']}
    reviewed = entries.get(row['source_path'])
    if reviewed:
        if (lock['validator_version'] != VERSION or row['revision'] != lock['corpus_revision']
                or row['sha256'] != reviewed['sha256']):
            raise ValueError('Reviewed expectation does not match pinned source/version')
        target['basis'] = reviewed['status']
        if reviewed['reviewed_rule'] is not None:
            target['rule'] = reviewed['reviewed_rule']
    return target


def verify(row, executable, lock):
    result = {'source_path': row['source_path'], 'sha256': row['sha256']}
    try:
        source = Path(row['local_path']).resolve()
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Fixture hash mismatch')
        target = expectation(row, lock)
        with tempfile.TemporaryFile() as stream:
            process = subprocess.run([str(executable), '--format', 'xml', '--flavour', 'ua1', str(source)],
                                     stdout=stream, stderr=subprocess.DEVNULL, timeout=40, check=False)
            stream.seek(0)
            raw = stream.read(MAX_REPORT + 1)
        parsed = parse_report(raw)
        # Compare *all* raw failed rules/counts, independently of filename labels.
        root = ET.fromstring(raw)
        raw_rules = {f"veraPDF:{r.get('clause')}:{r.get('testNumber')}": int(r.get('failedChecks'))
                     for r in root.findall('./jobs/job/validationReport/details/rule')
                     if r.get('status') == 'failed'}
        parsed_rules = {r['rule_id']: r['count'] for r in parsed}
        if raw_rules != parsed_rules or process.returncode != int(bool(raw_rules)):
            raise ValueError('Raw XML/parser/exit mismatch')
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Input modified')
        result.update(status='completed', parser_parity=True, actual_rules=raw_rules,
                      expectation=target,
                      filename_agrees=((target['filename_rule'] in raw_rules) == target['expected_failure']),
                      reviewed_agrees=((target['rule'] in raw_rules) == target['expected_failure']))
    except (OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired):
        result.update(status='failed', parser_parity=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--validator', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    lock = json.loads(Path('tests/corpus/verapdf-ua1-expectations.json').read_text())
    rows = [r for r in json.loads(args.manifest.read_text())
            if r['repo'] == 'veraPDF/veraPDF-corpus' and r['source_path'].startswith('PDF_UA-1/')]
    if not rows:
        parser.error('No PDF/UA-1 fixtures available')
    protected = [args.manifest] + [Path(row['local_path']) for row in rows]
    if any(args.out.resolve() == path.resolve() or
           (args.out.exists() and path.exists() and args.out.samefile(path)) for path in protected):
        parser.error('Output must not overwrite a manifest or fixture')
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = []
        for result in pool.map(lambda row: verify(row, args.validator.resolve(), lock), rows):
            results.append(result)
            if len(results) % 25 == 0:
                print(f'{len(results)}/{len(rows)} validator fixtures checked', flush=True)
    summary = {'validator_version': VERSION, 'fixtures': len(rows),
               'parser_parity': sum(r['parser_parity'] for r in results),
               'filename_agreement': sum(r.get('filename_agrees', False) for r in results),
               'reviewed_agreement': sum(r.get('reviewed_agrees', False) for r in results)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'summary': summary, 'results': results}, indent=2) + '\n')
    print(json.dumps(summary))
    return int(summary['parser_parity'] != len(rows) or summary['reviewed_agreement'] != len(rows))


if __name__ == '__main__':
    raise SystemExit(main())
