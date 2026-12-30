"""Exported reports hide source paths unless the caller explicitly opts in."""
import json
import shutil
from pathlib import Path

from pdfproof.cli import main
from spike.fixtures import generate


def make_inputs(tmp_path):
    source = tmp_path / 'fixtures'
    generate(source)
    private = tmp_path / 'private-client-person' / 'legal' / 'candidate.pdf'
    private.parent.mkdir(parents=True)
    shutil.copyfile(source / 'approved.pdf', private)
    return private


def run(private, output, html, *options):
    return main(['check', str(private), '--checks', 'privacy', '--out', str(output),
                 '--html', str(html), *options])


def test_json_and_html_use_anonymous_document_label_by_default(tmp_path):
    private = make_inputs(tmp_path)
    output, html = tmp_path / 'report.json', tmp_path / 'report.html'

    assert run(private, output, html) == 2
    document = json.loads(output.read_text(encoding='utf-8'))['documents'][0]
    serialized = output.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    assert document['file'] == 'Document 1'
    assert str(private) not in serialized
    assert 'private-client-person' not in serialized
    assert 'candidate.pdf' not in serialized
    assert 'Document 1' in html.read_text(encoding='utf-8')


def test_batch_report_labels_are_stable_and_sequential(tmp_path):
    fixtures = tmp_path / 'fixtures'
    generate(fixtures)
    private = tmp_path / 'private-team'
    private.mkdir()
    shutil.copyfile(fixtures / 'approved.pdf', private / 'one-secret-name.pdf')
    shutil.copyfile(fixtures / 'corrected.pdf', private / 'two-secret-name.pdf')
    output, html = tmp_path / 'batch.json', tmp_path / 'batch.html'

    assert main(['check', str(private), '--checks', 'privacy', '--out', str(output),
                 '--html', str(html)]) == 2
    report_text = output.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    assert [d['file'] for d in json.loads(output.read_text(encoding='utf-8'))['documents']] == [
        'Document 1', 'Document 2'
    ]
    assert str(private) not in report_text
    assert 'one-secret-name.pdf' not in report_text
    assert 'two-secret-name.pdf' not in report_text


def test_path_inclusion_requires_explicit_opt_in_and_still_masks_terms(tmp_path):
    private = make_inputs(tmp_path)
    output, html = tmp_path / 'path-report.json', tmp_path / 'path-report.html'

    assert run(private, output, html, '--include-input-paths') == 2
    serialized = output.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    assert str(private) in serialized

    terms = tmp_path / 'terms.txt'
    terms.write_text('private-client-person', encoding='utf-8')
    output, html = tmp_path / 'masked-report.json', tmp_path / 'masked-report.html'
    assert run(private, output, html, '--include-input-paths', '--terms', str(terms)) == 2
    document = json.loads(output.read_text(encoding='utf-8'))['documents'][0]
    serialized = output.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    assert document['file'] == '[redacted document 1]'
    assert 'private-client-person' not in serialized

