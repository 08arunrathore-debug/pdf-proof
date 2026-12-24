"""Corpus evidence must stay source-verified and distinct from certification."""
import hashlib
import json

from scripts.audit_public_corpus import annotate_ground_truth
from scripts.fetch_public_corpus import fetch


def test_cached_pdf_reuse_verifies_hash_and_never_overwrites(tmp_path):
    pdf = tmp_path / 'existing.pdf'
    original = b'%PDF-1.4 synthetic test bytes'
    pdf.write_bytes(original)
    digest = hashlib.sha256(original).hexdigest()
    row = {'url': 'https://example.invalid/fixture.pdf', 'sha256': digest}
    result = fetch(row, tmp_path, {digest: pdf})
    assert result['download'] == 'ok' and result['reused']
    # A stale hash mapping must fail, leaving the user's original untouched.
    bad = dict(row, sha256='0' * 64)
    result = fetch(bad, tmp_path, {'0' * 64: pdf})
    assert result['download'] == 'failed'
    assert pdf.read_bytes() == original


def test_ground_truth_measures_presence_without_disclosing_terms(tmp_path):
    secret, decoy = 'SYNTHETIC-CORPUS-7294', 'SYNTHETIC-DECOY-8326'
    terms = tmp_path / 'terms.txt'
    terms.write_text(secret + '\n' + decoy + '\n')
    truth = tmp_path / 'truth.json'
    truth.write_text(json.dumps({'terms': [secret, decoy], 'occurrences': [{'term': secret}]}))
    row = {'repo': 'synthetic', 'source_path': 'fixture.pdf', 'terms_file': str(terms),
           'ground_truth_file': str(truth), 'ground_truth_sha256': hashlib.sha256(truth.read_bytes()).hexdigest(),
           'ground_truth_url': 'https://example.invalid/truth.json'}
    result = [{'repo': 'synthetic', 'source_path': 'fixture.pdf', 'detected_term_indices': [1, 2]}]
    annotate_ground_truth(result, [row])
    assert result[0]['ground_truth']['expected_term_indices'] == [1]
    assert result[0]['ground_truth']['missing_term_indices'] == []
    assert result[0]['ground_truth']['additional_term_indices'] == [2]
    assert secret not in json.dumps(result) and decoy not in json.dumps(result)
    row['ground_truth_sha256'] = '0' * 64
    annotate_ground_truth(result, [row])
    assert result[0]['ground_truth'] == {'status': 'unavailable'}


def test_public_lock_contains_provenance_without_machine_paths():
    from pathlib import Path
    rows = json.loads(Path('tests/corpus/public-sources.json').read_text())
    assert len(rows) == 3033
    assert len({r['url'] for r in rows}) == len(rows)
    for row in rows:
        assert row['url'].startswith('https://')
        assert len(row['sha256']) == 64
        assert 'local_path' not in row and 'terms_file' not in row and 'ground_truth_file' not in row


def test_reviewed_validator_expectations_are_hash_and_version_bound():
    from pathlib import Path
    import pytest
    from scripts.verify_verapdf_corpus import expectation
    lock = json.loads(Path('tests/corpus/verapdf-ua1-expectations.json').read_text())
    for entry in lock['entries']:
        row = dict(entry, revision=lock['corpus_revision'])
        result = expectation(row, lock)
        assert result['filename_rule'] == entry['filename_rule']
        if entry['reviewed_rule'] is None:
            assert result['rule'] == result['filename_rule']
            assert result['basis'] == 'upstream_discrepancy'
        else:
            assert result['rule'] == entry['reviewed_rule']
        with pytest.raises(ValueError, match='pinned'):
            expectation(dict(row, sha256='0' * 64), lock)
        with pytest.raises(ValueError, match='pinned'):
            expectation(row, dict(lock, validator_version='other'))


def test_validator_parity_does_not_turn_another_failure_into_expected_rule(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from scripts.verify_verapdf_corpus import verify
    source = tmp_path / 'fixture.pdf'
    source.write_bytes(b'synthetic fixture')
    row = {'source_path': 'PDF_UA-1/7.2 Text/7.2-t41-fail-a.pdf',
           'local_path': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
    xml = b'''<report><buildInformation><releaseDetails id="core" version="1.30.4"/>
    <releaseDetails id="validation-model" version="1.30.4"/></buildInformation>
    <jobs><job><validationReport jobEndStatus="normal" profileName="PDF/UA-1 validation profile"
    isCompliant="false"><details><rule specification="ISO 14289-1:2014" clause="7.2"
    testNumber="42" status="failed" failedChecks="1"/></details></validationReport></job></jobs></report>'''
    def run(*args, **kwargs):
        kwargs['stdout'].write(xml)
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr('scripts.verify_verapdf_corpus.subprocess.run', run)
    result = verify(row, 'validator', {'entries': []})
    assert result['parser_parity'] is True
    assert result['actual_rules'] == {'veraPDF:7.2:42': 1}
    assert result['reviewed_agrees'] is False and result['filename_agrees'] is False


def test_validator_audit_requires_complete_source_bound_manifest():
    import pytest
    from scripts.verify_verapdf_corpus import locked_rows
    row = dict(repo='veraPDF/veraPDF-corpus', source_path='PDF_UA-1/example.pdf',
               revision='pinned', sha256='a' * 64, local_path='fixture.pdf')
    assert locked_rows([row], [row]) == [row]
    for manifest in ([], [row, row], [dict(row, sha256='b' * 64)],
                     [dict(row, revision='different')]):
        with pytest.raises(ValueError, match='every locked'):
            locked_rows(manifest, [row])


def test_validator_audit_distinguishes_timeout_and_missing_binary(tmp_path, monkeypatch):
    import subprocess
    from scripts.verify_verapdf_corpus import verify
    source = tmp_path / 'fixture.pdf'
    source.write_bytes(b'synthetic fixture')
    row = dict(source_path='PDF_UA-1/7.2 Text/7.2-t41-fail-a.pdf',
               local_path=str(source), sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    for error, reason in [(subprocess.TimeoutExpired('validator', 40), 'validator_timeout'),
                          (FileNotFoundError(), 'validator_unavailable')]:
        def run(*args, **kwargs):
            raise error
        monkeypatch.setattr('scripts.verify_verapdf_corpus.subprocess.run', run)
        result = verify(row, 'validator', {'entries': []})
        assert result['status'] == 'failed' and result['reason'] == reason
        assert not result['parser_parity'] and result['duration_seconds'] >= 0


def test_validator_audit_unreadable_input_is_not_a_missing_validator(tmp_path):
    from scripts.verify_verapdf_corpus import verify
    row = dict(source_path='PDF_UA-1/7.2 Text/7.2-t41-fail-a.pdf',
               local_path=str(tmp_path / 'absent.pdf'), sha256='0' * 64)
    result = verify(row, 'validator', {'entries': []})
    assert result['reason'] == 'input_unreadable'
    assert result['parser_parity'] is False
