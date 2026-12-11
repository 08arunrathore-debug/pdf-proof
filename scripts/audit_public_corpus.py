"""Run an installed CLI on a source/hash manifest; never alter corpus PDFs.

Manifest rows contain repo, revision, source_path, url, local_path, sha256,
(download=ok), and optionally a terms_file with one known term per line.
No network requests or upstream code execution are performed by this runner.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import time


def audit(row, args):
    result = {key: row.get(key) for key in ('repo', 'revision', 'source_path', 'url', 'sha256')}
    if row.get('download') != 'ok':
        return dict(result, execution='unavailable', reason=row.get('error', 'download_failed'))
    source = Path(row['local_path']).resolve()
    if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
        return dict(result, execution='failed', reason='source_hash_mismatch')
    identifier = hashlib.sha256((row['repo'] + '/' + row['source_path']).encode()).hexdigest()[:20]
    output = args.out / 'documents' / (identifier + '.json')
    report = output.with_suffix('.html')
    terms = Path(row.get('terms_file') or args.out / 'canary-terms.txt').resolve()
    secrets = terms.read_text(encoding='utf-8').splitlines()
    command = [str(args.cli.resolve()), 'check', str(source), '--checks', 'privacy,accessibility',
               '--terms', str(terms), '--match', 'normalized', '--baseline', str(source),
               '--timeout', '30', '--out', str(output.resolve()), '--html', str(report.resolve())]
    ua1 = ((row['repo'] == 'veraPDF/veraPDF-corpus' and row['source_path'].startswith('PDF_UA-1/'))
           or row.get('validation_profile') == 'PDF/UA-1')
    if args.validator and ua1:
        command += ['--verapdf', str(args.validator.resolve())]
    if args.ocr and row['repo'] != 'veraPDF/veraPDF-corpus' and row.get('terms_file'):
        command += ['--ocr', str(args.ocr.resolve())]
        if getattr(args, 'ocr_data', None):
            command += ['--ocr-data', str(args.ocr_data.resolve())]
        command += ['--ocr-languages', getattr(args, 'ocr_languages', 'eng')]
    started = time.monotonic()
    try:
        process = subprocess.run(command, capture_output=True, timeout=110, check=False)
        result.update(exit_code=process.returncode, seconds=round(time.monotonic() - started, 3))
        if any(term and term.encode() in process.stdout + process.stderr for term in secrets):
            return dict(result, execution='failed', reason='diagnostic_masking_failure')
        if not output.is_file() or not report.is_file():
            return dict(result, execution='failed', reason='reports_missing')
        content = output.read_text(encoding='utf-8') + report.read_text(encoding='utf-8')
        if any(term and term in content for term in secrets):
            return dict(result, execution='failed', reason='report_masking_failure')
        data = json.loads(output.read_text(encoding='utf-8'))
        doc = data['documents'][0]
        result.update(execution='completed', policy=data['policy'], error=doc.get('error'),
                      coverage=doc['coverage'], inventory=doc.get('inventory'),
                      page_coverage=doc.get('page_coverage'), reading_order=doc.get('reading_order', {}).get('status'),
                      finding_counts=dict(Counter(f['rule_id'] for f in doc['findings'])),
                      detected_term_indices=sorted({f['term_index'] for f in doc['findings'] if 'term_index' in f}),
                      known_terms=len(secrets) if row.get('terms_file') else 0,
                      report='documents/' + report.name)
        if ua1 and args.validator:
            match = re.search(r'/([\d.-]+)-t(\d+)-(pass|fail)-', row['source_path'])
            stage = doc['coverage'].get('accessibility', {}).get('stages', {}).get('verapdf', {})
            result['validator'] = stage
            if match:
                clause, test, expectation = match.groups()
                # One pinned fixture uses 7-18.3 for clause 7.18.3.
                clause = clause.replace('-', '.')
                rule = f'veraPDF:{clause}:{int(test)}'
                actual = rule in result['finding_counts']
                result['target_rule'] = dict(rule=rule, expected_failure=expectation == 'fail',
                                             observed_failure=actual,
                                             agrees=(actual == (expectation == 'fail')) if stage.get('status') == 'completed' else None)
        expected_exit = 2 if any(c['status'] in ('failed', 'partial') for c in doc['coverage'].values()) else int(data['policy']['blocking_findings'])
        if process.returncode != expected_exit:
            result.update(execution='failed', reason='exit_contract_mismatch')
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['sha256']:
            result.update(execution='failed', reason='input_modified')
    except subprocess.TimeoutExpired:
        result.update(execution='failed', reason='harness_timeout')
    except (OSError, ValueError, KeyError, TypeError):
        result.update(execution='failed', reason='harness_or_report_error')
    return result


def annotate_ground_truth(results, manifest):
    """Compare term presence only; never export term strings or claim occurrence recall."""
    sources = {(r['repo'], r['source_path']): r for r in manifest}
    for result in results:
        row = sources[(result['repo'], result['source_path'])]
        if not row.get('ground_truth_file'):
            continue
        try:
            raw = Path(row['ground_truth_file']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != row['ground_truth_sha256']:
                raise ValueError('ground truth hash mismatch')
            data = json.loads(raw)
            terms = list(dict.fromkeys(Path(row['terms_file']).read_text(encoding='utf-8').splitlines()))
            planted = {o['term'] for o in data['occurrences']}
            if not planted <= set(terms):
                raise ValueError('unmatched ground truth terms')
            expected = sorted(terms.index(term) + 1 for term in planted)
            observed = set(result.get('detected_term_indices', []))
            result['ground_truth'] = {
                'source': row['ground_truth_url'], 'sha256': row['ground_truth_sha256'],
                'measurement': 'term_presence_not_occurrence_recall',
                'expected_term_indices': expected,
                'missing_term_indices': sorted(set(expected) - observed),
                'additional_term_indices': sorted(observed - set(expected)),
            }
        except (OSError, ValueError, KeyError, TypeError):
            result['ground_truth'] = {'status': 'unavailable'}
    return results


def render_index(results, out):
    columns = ('Source', 'Execution', 'Exit', 'Findings', 'Planted term presence', 'Reading order / limitation', 'Report')
    body = []
    for row in results:
        truth = row.get('ground_truth', {})
        expected = truth.get('expected_term_indices')
        presence = ('not labelled' if expected is None else
                    str(len(expected) - len(truth['missing_term_indices'])) + '/' + str(len(expected)))
        values = [row['repo'] + ': ' + row['source_path'], row['execution'], str(row.get('exit_code', '—')),
                  str(sum(row.get('finding_counts', {}).values())), presence, row.get('error') or row.get('reading_order') or row.get('reason', '—')]
        cells = ''.join('<td>' + html.escape(v) + '</td>' for v in values)
        if row.get('report'):
            cells += '<td><a href="' + html.escape(row['report'], quote=True) + '" aria-label="Open report for ' + html.escape(row['source_path'], quote=True) + '">Open report</a></td>'
        else:
            cells += '<td>Unavailable</td>'
        body.append('<tr>' + cells + '</tr>')
    page = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>PDF Proof public corpus audit</title><style>body{font:16px/1.5 system-ui;max-width:1400px;margin:2rem auto;padding:1rem;color:#172536;background:#f6f8fb}table{border-collapse:collapse;width:100%;background:white}th,td{text-align:left;padding:.7rem;border:1px solid #ccd4de;overflow-wrap:anywhere}a{color:#154fc0}a:focus{outline:3px solid #db6b00}.scroll{overflow:auto}</style>
<main><h1>PDF Proof public corpus audit</h1><p>Exit 2 means coverage is incomplete. Execution completed means the test ran; it does not certify document safety or accessibility. Term presence is measured only where source-verified occurrence labels are available: a term needs at least one observation. This does not measure detection of every occurrence. Other runs use an absent canary and test robustness, inventory and coverage. Reading-order runs compare each PDF against itself, not an approved revision. PDF/A and PDF/UA-2 fixtures are not treated as PDF/UA-1 ground truth.</p><p>'''
    executions = Counter(r['execution'] for r in results)
    page += (f"{len(results):,} entries; {executions['completed']:,} completed test executions; "
             f"{len(results) - executions['completed']:,} unavailable or failed test executions.</p>"
             '<p><a href="results.json">Open full JSON results</a></p>')
    environment = out / 'environment.json'
    if environment.exists():
        metadata = json.loads(environment.read_text(encoding='utf-8'))
        page += '<p>' + html.escape(metadata.get('pdfa_suite', '')) + '. ' + html.escape(metadata.get('pdf_corpora_index', '')) + '.</p>'
        page += '<p><a href="environment.json">Environment and tested wheel fingerprint</a></p>'

    summary = []
    for source in sorted({r['repo'] for r in results}):
        group = [r for r in results if r['repo'] == source]
        summary.append('<tr><th scope="row">' + html.escape(source) + '</th><td>' + str(len(group)) + '</td><td>' + str(sum(r.get('execution') == 'completed' for r in group)) + '</td><td>' + str(sum(bool(r.get('error')) for r in group)) + '</td><td>' + str(sum(r.get('reading_order') == 'compared' for r in group)) + '</td></tr>')
    page += '<h2>By source</h2><div class="scroll" tabindex="0" role="region" aria-label="Source summary"><table><caption>Completed execution does not imply complete coverage</caption><thead><tr><th scope="col">Source</th><th scope="col">Entries</th><th scope="col">Executed</th><th scope="col">Inspection errors or limits</th><th scope="col">Self comparisons resolved</th></tr></thead><tbody>' + ''.join(summary) + '</tbody></table></div><h2>Individual results</h2>'
    page += '<div class="scroll" tabindex="0" role="region" aria-label="Individual PDF results"><table><caption>One row per source PDF</caption><thead><tr>'
    page += ''.join('<th scope="col">' + c + '</th>' for c in columns) + '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div></main></html>'
    (out / 'index.html').write_text(page, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--cli', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--validator', type=Path)
    parser.add_argument('--ocr', type=Path)
    parser.add_argument('--ocr-data', type=Path)
    parser.add_argument('--ocr-languages', default='eng')
    parser.add_argument('--workers', type=int, default=4, choices=range(1, 9))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'documents').mkdir(exist_ok=True)
    (args.out / 'canary-terms.txt').write_text('PDFPROOF-SYNTHETIC-ABSENT-CANARY-738596\n', encoding='utf-8')
    rows = json.loads(args.manifest.read_text(encoding='utf-8'))
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        tasks = [pool.submit(audit, row, args) for row in rows]
        for future in as_completed(tasks):
            results.append(future.result())
            if len(results) % 100 == 0:
                print(f'{len(results)}/{len(rows)} PDFs inspected', flush=True)
    results.sort(key=lambda r: (r['repo'], r['source_path']))
    annotate_ground_truth(results, rows)
    (args.out / 'results.json').write_text(json.dumps(results, indent=2) + '\n', encoding='utf-8')
    render_index(results, args.out)
    print(json.dumps(dict(Counter(r['execution'] for r in results))), flush=True)


if __name__ == '__main__':
    main()
