"""Check pinned PDF/UA-1 fixtures against real XML and reviewed rule identities.

Run with python -m scripts.verify_verapdf_corpus. No downloads, PDF writes, or
observed-result-derived expectations. Raw filename disagreement remains visible.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from pdfproof.verapdf import parse_report, UnsupportedVersion, VERSION, MAX_REPORT


def locked_rows(manifest, sources):
    """Require exactly the checked-in UA-1 corpus, not a self-labelled subset."""
    def selected(rows):
        return [r for r in rows if r['repo'] == 'veraPDF/veraPDF-corpus'
                and r['source_path'].startswith('PDF_UA-1/')]
    rows, expected = selected(manifest), selected(sources)
    identities = [(r['source_path'], r['revision'], r['sha256']) for r in rows]
    wanted = [(r['source_path'], r['revision'], r['sha256']) for r in expected]
    if not wanted or len(identities) != len(set(identities)) or sorted(identities) != sorted(wanted):
        raise ValueError('Manifest must contain every locked UA-1 fixture exactly once')
    return rows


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
    started = time.perf_counter()
    phase = 'input'
    result = {'source_path': row['source_path'], 'sha256': row['sha256']}
    try:
        source = Path(row['local_path']).resolve()
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Fixture hash mismatch')
        target = expectation(row, lock)
        phase = 'validator'
        with tempfile.TemporaryFile() as stream:
            process = subprocess.run([str(executable), '--format', 'xml', '--flavour', 'ua1', str(source)],
                                     stdout=stream, stderr=subprocess.DEVNULL, timeout=40, check=False)
            stream.seek(0)
            raw = stream.read(MAX_REPORT + 1)
        parsed = parse_report(raw)
        # Compare *all* raw failed rules/counts, independently of filename labels.
        root = ET.fromstring(raw)
        versions = {n.get('id'): n.get('version') for n in root.findall('./buildInformation/releaseDetails')}
        report = root.find('./jobs/job/validationReport')
        raw_rules = {f"veraPDF:{r.get('clause')}:{r.get('testNumber')}": int(r.get('failedChecks'))
                     for r in root.findall('./jobs/job/validationReport/details/rule')
                     if r.get('status') == 'failed'}
        parsed_rules = {r['rule_id']: r['count'] for r in parsed}
        if raw_rules != parsed_rules or process.returncode != int(bool(raw_rules)):
            raise ValueError('Raw XML/parser/exit mismatch')
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Input modified')
        result.update(status='completed', parser_parity=True, actual_rules=raw_rules,
                      profile=report.get('profileName'), observed_versions=versions,
                      xml_sha256=hashlib.sha256(raw).hexdigest(),
                      validator_exit=process.returncode, source_unchanged=True,
                      failed_checks=sum(raw_rules.values()),
                      expectation=target,
                      filename_agrees=((target['filename_rule'] in raw_rules) == target['expected_failure']),
                      reviewed_agrees=((target['rule'] in raw_rules) == target['expected_failure']))
    except subprocess.TimeoutExpired:
        result.update(status='failed', parser_parity=False, reason='validator_timeout')
    except UnsupportedVersion:
        result.update(status='failed', parser_parity=False, reason='validator_wrong_version')
    except OSError:
        result.update(status='failed', parser_parity=False,
                      reason='input_unreadable' if phase == 'input' else 'validator_unavailable')
    except (ValueError, ET.ParseError):
        result.update(status='failed', parser_parity=False, reason='invalid_fixture_or_validator_report')
    result['duration_seconds'] = round(time.perf_counter() - started, 6)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--validator', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    lock = json.loads(Path('tests/corpus/verapdf-ua1-expectations.json').read_text())
    try:
        rows = locked_rows(json.loads(args.manifest.read_text()),
                           json.loads(Path('tests/corpus/public-sources.json').read_text()))
    except ValueError as error:
        parser.error(str(error))
    protected = [args.manifest, args.validator, Path('tests/corpus/public-sources.json'),
                 Path('tests/corpus/verapdf-ua1-expectations.json')] + [Path(row['local_path']) for row in rows]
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
               'profile': 'PDF/UA-1', 'specification': 'ISO 14289-1:2014',
               'corpus_revisions': sorted({r['revision'] for r in rows}),
               'source_lock_sha256': hashlib.sha256(Path('tests/corpus/public-sources.json').read_bytes()).hexdigest(),
               'expectation_lock_sha256': hashlib.sha256(Path('tests/corpus/verapdf-ua1-expectations.json').read_bytes()).hexdigest(),
               'recorded_at': datetime.now(timezone.utc).isoformat(),
               'completed': sum(r['status'] == 'completed' for r in results),
               'execution_or_parser_failures': sum(r['status'] != 'completed' for r in results),
               'parser_parity': sum(r['parser_parity'] for r in results),
               'filename_agreement': sum(r.get('filename_agrees', False) for r in results),
               'reviewed_agreement': sum(r.get('reviewed_agrees', False) for r in results)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({'summary': summary, 'results': results}, indent=2) + '\n')
    print(json.dumps(summary))
    return int(summary['parser_parity'] != len(rows) or summary['reviewed_agreement'] != len(rows))


if __name__ == '__main__':
    raise SystemExit(main())
