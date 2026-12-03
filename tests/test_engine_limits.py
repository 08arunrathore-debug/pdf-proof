"""Exercise bounded-worker and batch-limit outcomes."""

import hashlib
import io
import json
import queue
import subprocess
import sys
from pathlib import Path

import pikepdf
import pytest

from pdfproof import engine
from spike.fixtures import generate


@pytest.mark.parametrize(('alive', 'reason'), [
    (True, 'worker_timeout'),
    (False, 'worker_failed'),
])
def test_worker_timeout_and_failure_have_specific_coverage(monkeypatch, tmp_path, alive, reason):
    class FakeQueue:
        closed = False
        joined = False

        def get(self, *, timeout):
            assert timeout == 3
            raise queue.Empty

        def close(self):
            self.closed = True

        def join_thread(self):
            self.joined = True

    class FakeProcess:
        started = False
        terminated = False
        joined = False

        def start(self):
            self.started = True

        def is_alive(self):
            return alive

        def terminate(self):
            self.terminated = True

        def join(self):
            self.joined = True

    class FakeContext:
        output = FakeQueue()
        process = FakeProcess()

        def Queue(self, *, maxsize):
            assert maxsize == 1
            return self.output

        def Process(self, *, target, args):
            assert target is engine._inventory
            assert args[-1] is self.output
            return self.process

    context = FakeContext()
    monkeypatch.setattr(engine.multiprocessing, 'get_context', lambda mode: context if mode == 'spawn' else None)
    result = engine.inspect_file(tmp_path / 'file.pdf', {'privacy'}, scope='native-text', timeout=3)
    assert result['error'] == reason
    assert result['coverage']['privacy']['status'] == 'failed'
    assert result['coverage']['privacy']['stages']['native_text'] == {'status': 'failed', 'reason': reason}
    assert result['coverage']['accessibility'] == {'status': 'skipped', 'reason': 'not_requested'}
    assert result['findings'] == []
    assert context.process.started and context.process.joined
    assert context.process.terminated is alive
    assert context.output.closed and context.output.joined


def test_page_count_limit_reports_fingerprint_and_failed_coverage(tmp_path):
    source = tmp_path / 'two-pages.pdf'
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page()
    pdf.add_blank_page()
    pdf.save(source)
    pdf.close()
    fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()

    result = engine.inspect_file(source, {'privacy'}, scope='native-text', max_pages=1)
    assert result['error'] == 'page_count_limit'
    assert result['sha256'] == fingerprint
    assert result['coverage']['privacy']['stages']['native_text'] == {
        'status': 'failed', 'reason': 'page_count_limit',
    }
    assert hashlib.sha256(source.read_bytes()).hexdigest() == fingerprint


def test_file_growing_during_hash_is_stopped_at_size_limit(monkeypatch, tmp_path):
    source = tmp_path / 'growing.pdf'
    source.write_bytes(b'x')  # Initial stat reports a file below the configured limit.
    original_open = Path.open

    def open_after_growth(path, *args, **kwargs):
        if path == source:
            return io.BytesIO(b'x' * 11)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', open_after_growth)
    output = queue.SimpleQueue()
    engine._inventory(source, 10, 100, {'privacy'}, (), 'exact', None, 'full', output)
    assert output.get_nowait() == {'error': 'file_size_limit'}


def test_oversized_input_does_not_stop_mixed_batch(tmp_path):
    generate(tmp_path)
    large = tmp_path / 'oversized.pdf'
    # A sparse file tests the shipping size limit without writing 100 MiB of data.
    with large.open('wb') as output:
        output.truncate(100 * 1024 * 1024 + 1)
    invalid = tmp_path / 'invalid.pdf'
    invalid.write_bytes(b'not a PDF')
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826\n', encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run(
        [sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path), '--checks', 'privacy',
         '--scope', 'native-text', '--terms', str(terms), '--out', str(report)],
        capture_output=True, check=False,
    )
    assert result.returncode == 2
    documents = {d['file'].rsplit('/', 1)[-1].rsplit('\\', 1)[-1]: d
                 for d in json.loads(report.read_text(encoding='utf-8'))['documents']}
    for name, reason in [('oversized.pdf', 'file_size_limit'), ('invalid.pdf', 'unreadable_or_invalid_pdf')]:
        assert documents[name]['error'] == reason
        assert documents[name]['coverage']['privacy']['stages']['native_text'] == {
            'status': 'failed', 'reason': reason,
        }
    assert documents['approved.pdf']['coverage']['privacy']['status'] == 'completed'
    assert documents['defective.pdf']['findings'][0]['rule_id'] == 'PRIV-TERM-001'
    assert large.stat().st_size == 100 * 1024 * 1024 + 1
