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
