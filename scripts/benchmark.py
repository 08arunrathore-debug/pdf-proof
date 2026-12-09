"""Measure labeled synthetic fixtures; do not infer customer accuracy from them."""
import argparse
from collections import Counter
from importlib.metadata import version
import hashlib
import json
import math
import platform
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time


def percentile95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=5)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 100:
        parser.error('--repeats must be between 1 and 100')
    root = Path(__file__).resolve().parent.parent
    manifest = json.loads((root / 'fixtures/manifest.json').read_text())
    command = [sys.executable, '-m', 'pdfproof.cli', 'check']
    rows = []
    rules = {rule: {'cases': 0, 'expected_positive': 0, 'detected_positive': 0,
                    'missed_positive': 0, 'unexpected_positive': 0}
             for rule in (*manifest['rules'], 'PRIV-OVERLAY-001')}
    with tempfile.TemporaryDirectory(prefix='pdfproof-benchmark-') as temporary:
        work = Path(temporary)
        subprocess.run([sys.executable, '-m', 'spike.fixtures'], cwd=work, check=True)
        inputs = work / 'fixtures'
        terms = work / 'terms.txt'
        terms.write_text(manifest['synthetic_term'], encoding='utf-8')
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs.glob('*.pdf')}
        for case in manifest['fixtures']:
            for workflow in ('full', 'native-text'):
                elapsed = []
                codes = []
                for _ in range(args.repeats):
                    report, html = work / 'report.json', work / 'report.html'
                    for output in (report, html):
                        output.unlink(missing_ok=True)
                    options = ['--checks', 'privacy,accessibility', '--baseline', str(inputs / 'approved.pdf')] if workflow == 'full' else ['--checks', 'privacy', '--scope', 'native-text']
                    start = time.perf_counter()
                    result = subprocess.run(command + [str(inputs / case['file']), *options,
                        '--terms', str(terms), '--out', str(report), '--html', str(html)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=100)
                    elapsed.append(time.perf_counter() - start)
                    data = json.loads(report.read_text(encoding='utf-8'))
                    if manifest['synthetic_term'] in report.read_text() + html.read_text():
                        raise RuntimeError('Benchmark report masking failed')
                    expected_code = 2 if workflow == 'full' else int(case['expect']['PRIV-TERM-001'] > 0)
                    if result.returncode != expected_code:
                        raise RuntimeError('Benchmark policy outcome differs from labeled expectation')
                    codes.append(result.returncode)
                    counts = Counter(f['rule_id'] for f in data['documents'][0]['findings'])
                    if workflow == 'full':
                        expected = {**case['expect'], 'PRIV-OVERLAY-001': int(case['file'] == 'defective.pdf')}
                        for rule, count in expected.items():
                            if counts[rule] != count:
                                raise RuntimeError('Benchmark finding counts differ from labeled expectation')
                        if len(elapsed) == 1:
                            for rule, count in expected.items():
                                stats = rules[rule]
                                stats['cases'] += 1
                                stats['expected_positive'] += int(count > 0)
                                stats['detected_positive'] += int(count > 0 and counts[rule] > 0)
                                stats['missed_positive'] += int(count > 0 and counts[rule] == 0)
                                stats['unexpected_positive'] += int(count == 0 and counts[rule] > 0)
                rows.append({'fixture': case['file'], 'workflow': workflow, 'runs': args.repeats,
                             'median_seconds': round(statistics.median(elapsed), 4),
                             'p95_seconds_nearest_rank': round(percentile95(elapsed), 4),
                             'exit_codes': sorted(set(codes))})
        unchanged = all(hashlib.sha256(p.read_bytes()).hexdigest() == hashes[p.name] for p in inputs.glob('*.pdf'))
        if not unchanged:
            raise RuntimeError('Benchmark changed an input')
    revision = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    cpu = platform.processor() or 'not reported'
    if Path('/proc/cpuinfo').exists():
        for line in Path('/proc/cpuinfo').read_text().splitlines():
            if line.startswith('model name'):
                cpu = line.split(':', 1)[1].strip()
                break
    summary = {'scope': 'four synthetic one-page fixtures; no customer accuracy or performance claim',
               'revision': revision,
               'working_tree_dirty': bool(subprocess.run(['git', 'status', '--porcelain'], cwd=root, capture_output=True, text=True, check=True).stdout),
               'benchmark_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               'fixture_manifest_sha256': hashlib.sha256((root / 'fixtures/manifest.json').read_bytes()).hexdigest(),
               'corpus_size': len(manifest['fixtures']),
               'repeats_per_fixture_per_workflow': args.repeats,
               'environment': {'os': platform.system(), 'os_release': platform.release(),
                               'architecture': platform.machine(), 'cpu': cpu,
                               'python': platform.python_version(),
                               'pikepdf': version('pikepdf'), 'pypdfium2': version('pypdfium2')},
               'rules': rules, 'unchanged_inputs': unchanged, 'measurements': rows,
               'limitations': ['Only three labeled rules are measured.',
                   'Counts use distinct fixture cases, not repeated runs.',
                   'Timing includes CLI startup, inspection and report writes; no warmup excluded.',
                   'The scoped clean controls produced no false policy blocks.',
                   'Full scope remains incomplete (exit 2), including clean controls.',
                   'No OCR, human review, real-world precision or production latency is measured.']}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print('Synthetic benchmark passed; aggregate results saved.')


if __name__ == '__main__':
    main()
