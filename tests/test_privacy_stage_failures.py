"""Independent privacy stages retain evidence when another stage fails."""
import hashlib
import json
import queue
import subprocess
import sys

import pikepdf
import pytest

from pdfproof import engine


TERM = 'SYNTHETIC-STAGE-SECRET-736'
UNTRUSTED_ERROR = 'sensitive-parser-error-963'


def make_two_page_pdf(path):
    pdf = pikepdf.Pdf.new()
    font = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    for _ in range(2):
        page = pdf.add_blank_page(page_size=(400, 200))
        page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
        page.obj.Contents = pdf.make_stream(
            b'BT /F1 11 Tf 10 120 Td (' + TERM.encode() + b') Tj ET')
    pdf.save(path)
    pdf.close()


def test_invalid_annotation_inventory_does_not_discard_native_matches(tmp_path):
    source = tmp_path / 'invalid-annotation.pdf'
    make_two_page_pdf(source)
    with pikepdf.open(source, allow_overwriting_input=True) as pdf:
        pdf.pages[0].obj.Annots = pikepdf.Array([42])
        pdf.save(source)
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    proc = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(source),
                           '--checks', 'privacy,accessibility', '--terms', str(terms),
                           '--out', str(report), '--html', str(html)], capture_output=True)
    assert proc.returncode == 2
    doc = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
    assert doc['inventory']['link_annotations'] is None
    assert doc['coverage']['privacy']['stages']['link_inventory'] == {
        'status': 'failed', 'reason': 'link_inventory_unresolved'}
    assert 'link_inventory' not in doc['coverage']['accessibility']['stages']
    assert [f['page'] for f in doc['findings'] if f.get('source') == 'page_text'
            and f['rule_id'] == 'PRIV-TERM-001'] == [1, 2]
    assert TERM not in report.read_text() + html.read_text()
    assert TERM.encode() not in proc.stdout + proc.stderr


@pytest.mark.parametrize(('stage', 'error_field', 'expected_error'), [
    ('contact', 'contact_discovery_error', 'contact_discovery_unresolved'),
    ('overlay', 'overlay_assessment_error', 'overlay_assessment_unresolved'),
])
def test_failure_in_one_privacy_stage_preserves_independent_results(
        tmp_path, monkeypatch, stage, error_field, expected_error):
    source = tmp_path / 'two-pages.pdf'
    make_two_page_pdf(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    calls = []
    if stage == 'contact':
        original = engine.ContactDiscovery.inspect_page

        def fail_first_contact(self, text, page_number):
            calls.append(page_number)
            if page_number == 1:
                raise ValueError(UNTRUSTED_ERROR + TERM)
            return original(self, text, page_number)

        monkeypatch.setattr(engine.ContactDiscovery, 'inspect_page', fail_first_contact)
    else:
        original = engine.observe

        def fail_first_overlay(page, findings, page_number):
            calls.append(page_number)
            if page_number == 1:
                raise ValueError(UNTRUSTED_ERROR + TERM)
            return original(page, findings, page_number)

        monkeypatch.setattr(engine, 'observe', fail_first_overlay)

    output = queue.SimpleQueue()
    engine._inventory(source, 1_000_000, 10, {'privacy', 'accessibility'},
                      [TERM], 'exact', None, 'full', output)
    result = output.get_nowait()
    assert 'error' not in result
    assert result[error_field] == expected_error
    other_field = 'overlay_assessment_error' if stage == 'contact' else 'contact_discovery_error'
    assert result.get(other_field) is None
    matches = [f for f in result['findings']
               if f['rule_id'] == 'PRIV-TERM-001' and f['source'] == 'page_text']
    assert [(f['page'], f['count']) for f in matches] == [(1, 1), (2, 1)]
    assert all(f['result_type'] == 'confirmed_match' for f in matches)
    assert any(f['module'] == 'accessibility' for f in result['findings'])
    assert calls == [1, 2]
    serialized = json.dumps(result)
    assert TERM not in serialized and UNTRUSTED_ERROR not in serialized
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before

    class CompletedQueue:
        def get(self, *, timeout):
            return result

        def close(self):
            pass

        def join_thread(self):
            pass

    class CompletedProcess:
        def start(self):
            pass

        def is_alive(self):
            return False

        def join(self, timeout=None):
            pass

    class CompletedContext:
        def Queue(self, *, maxsize):
            return CompletedQueue()

        def Process(self, *, target, args):
            return CompletedProcess()

    monkeypatch.setattr(engine.multiprocessing, 'get_context', lambda mode: CompletedContext())
    inspected = engine.inspect_file(source, {'privacy', 'accessibility'})
    stage_name = 'contact_discovery' if stage == 'contact' else 'overlay_assessment'
    assert inspected['coverage']['privacy']['stages'][stage_name] == {
        'status': 'failed', 'reason': expected_error,
    }


def test_native_parser_failure_retains_independent_object_matches(tmp_path, monkeypatch):
    source = tmp_path / 'metadata.pdf'
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page()
    pdf.docinfo['/Subject'] = TERM
    pdf.save(source)
    pdf.close()
    before = hashlib.sha256(source.read_bytes()).hexdigest()

    def broken_document(*args, **kwargs):
        raise ValueError(UNTRUSTED_ERROR + TERM)

    monkeypatch.setattr(engine.pdfium, 'PdfDocument', broken_document)
    output = queue.SimpleQueue()
    engine._inventory(source, 1_000_000, 10, {'privacy'}, [TERM], 'exact', None, 'full', output)
    result = output.get_nowait()
    assert result['error'] == 'unreadable_or_invalid_pdf'
    assert result['sha256'] == before
    assert any(f['source'] == 'document_info' for f in result['findings'])
    assert TERM not in json.dumps(result) and UNTRUSTED_ERROR not in json.dumps(result)
