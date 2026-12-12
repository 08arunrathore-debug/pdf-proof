import pytest

from pdfproof.coverage import PROFILES, apply_profile
from pdfproof.policy import evaluate, exit_code


@pytest.mark.parametrize('profile', PROFILES)
def test_every_profile_requires_each_declared_stage(profile):
    document = {'coverage': {}, 'findings': []}
    apply_profile(document, profile, 0.25)
    assert exit_code(evaluate([document])) == 2
    assert document['inspection']['coverage']['required'] == sum(map(len, PROFILES[profile].values()))
    assert document['inspection']['coverage']['completed'] == 0
    assert document['inspection']['duration_seconds'] == 0.25


@pytest.mark.parametrize('profile', PROFILES)
def test_observed_completion_and_failure_precedence(profile):
    document = {'coverage': {
        module: {'status': 'partial', 'stages': {
            stage: {'status': 'completed', 'reason': 'observed_completion'}
            for stage in stages}} for module, stages in PROFILES[profile].items()},
        'findings': [{'result_type': 'confirmed_match', 'severity': 'high'}]}
    apply_profile(document, profile, 1)
    assert exit_code(evaluate([document])) == 1
    assert document['inspection']['coverage']['percentage'] == 100
    document['error'] = 'worker_timeout'
    apply_profile(document, profile, 1)
    assert exit_code(evaluate([document])) == 2
    assert evaluate([document])['blocking_findings'] is True
    assert document['inspection']['coverage']['completed'] == 0


def test_machine_profile_excludes_other_checks_without_claiming_their_completion():
    document = {'coverage': {'accessibility': {'status': 'partial', 'stages': {
        'verapdf': {'status': 'completed'},
        'reading_order': {'status': 'failed', 'reason': 'unresolved'}}}}, 'findings': []}
    apply_profile(document, 'pdfua-machine', 1)
    assert exit_code(evaluate([document])) == 0
    excluded = next(s for s in document['inspection']['stages'] if s['stage'] == 'reading_order')
    assert excluded['status'] == 'failed'
    assert excluded['required'] is False


@pytest.mark.parametrize(('fixture', 'expected'), [('approved.pdf', 0), ('defective.pdf', 1)])
def test_profile_cli_reports_scoped_outcome(fixture, expected, tmp_path):
    import json
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path / 'fixtures')
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    assert main(['check', str(tmp_path / 'fixtures' / fixture), '--profile', 'native-text',
                 '--terms', str(terms), '--out', str(output), '--html', str(html)]) == expected
    report = json.loads(output.read_text())
    assert report['schema_version'] == '0.2'
    assert report['documents'][0]['inspection']['coverage']['percentage'] == 100
    stage = report['documents'][0]['inspection']['stages'][0]
    assert stage['duration_reason'] == 'measured'
    assert stage['duration_seconds'] >= 0
    assert '1/1 mandatory stages completed' in html.read_text()
    assert 'SYNTHETIC-ID-4826' not in output.read_text() + html.read_text()
