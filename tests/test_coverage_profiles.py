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
    assert report['schema_version'] == '0.3'
    assert report['documents'][0]['inspection']['coverage']['percentage'] == 100
    stage = report['documents'][0]['inspection']['stages'][0]
    assert stage['duration_reason'] == 'measured'
    assert stage['duration_seconds'] >= 0
    assert '1/1 mandatory stages completed' in html.read_text()
    assert 'SYNTHETIC-ID-4826' not in output.read_text() + html.read_text()


def test_stage_locations_are_not_borrowed_from_other_extractors():
    from pdfproof.coverage import stage_evidence
    document = {'findings': [
        {'module': 'privacy', 'source': 'page_text', 'rule_id': 'PRIV-TERM-001', 'page': 1},
        {'module': 'privacy', 'source': 'annotation_contents', 'rule_id': 'PRIV-TERM-001', 'page': 2},
        {'module': 'privacy', 'source': 'rendered_page_ocr', 'rule_id': 'PRIV-OCR-001', 'page': 3},
        {'module': 'privacy', 'source': 'page_text', 'rule_id': 'PRIV-CONTACT-001', 'page': 4},
        {'module': 'privacy', 'rule_id': 'PRIV-OVERLAY-001', 'page': 5}],
        'page_coverage': [{'page': 6, 'reason': 'image_content_not_inspected'}]}
    for stage, pages in [('native_text', [1, 6]), ('object_fields', [2]), ('ocr', [3]),
                         ('contact_discovery', [4]), ('overlay_assessment', [5])]:
        evidence, actual, objects = stage_evidence(document, 'privacy', stage)
        assert actual == pages
        assert evidence['finding_count'] == 1
        assert objects == []


def test_reading_order_evidence_preserves_only_numeric_references():
    from pdfproof.coverage import stage_evidence
    document = {'findings': [{'module': 'accessibility', 'source': 'tag_structure',
        'changes': [{'before': [{'page': 1, 'mcid': 2, 'text': 'PRIVATE'}],
                     'after': [{'page': 2, 'mcid': 3, 'stream': 8, 'text': 'PRIVATE'}]}]}]}
    evidence, pages, objects = stage_evidence(document, 'accessibility', 'reading_order')
    assert pages == [1, 2]
    assert objects == [{'page': 1, 'mcid': 2}, {'page': 2, 'mcid': 3, 'stream': 8}]
    assert 'PRIVATE' not in str((evidence, pages, objects))


@pytest.mark.parametrize('reason', ['worker_timeout', 'worker_failed', 'unreadable_or_invalid_pdf'])
def test_aborted_workers_never_report_completed_stages_or_invent_timings(reason):
    document = {'error': reason, 'findings': [], 'coverage': {}}
    apply_profile(document, 'native-text', 0.2)
    stage = document['inspection']['stages'][0]
    assert stage['status'] == 'failed'
    assert stage['reason'] == reason
    assert stage['applicable'] is None
    assert stage['duration_seconds'] is None
    assert exit_code(evaluate([document])) == 2


@pytest.mark.parametrize('profile', ['extended-privacy', 'combined'])
def test_limited_profiles_keep_findings_without_claiming_complete_coverage(profile, tmp_path):
    import json
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path / 'fixtures')
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'report.json'
    assert main(['check', str(tmp_path / 'fixtures' / 'defective.pdf'), '--profile', profile,
                 '--terms', str(terms), '--out', str(output)]) == 2
    report = json.loads(output.read_text())
    assert report['policy']['blocking_findings'] is True
    assert report['documents'][0]['inspection']['coverage']['percentage'] < 100
    assert any(f['result_type'] == 'confirmed_match' for f in report['documents'][0]['findings'])


@pytest.mark.parametrize(('fixture', 'expected'), [('approved.pdf', 0), ('defective.pdf', 1)])
def test_standard_scope_completes_only_with_observed_field_traversal(fixture, expected, tmp_path):
    import json
    import pikepdf
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path / 'fixtures')
    candidate = tmp_path / 'candidate.pdf'
    with pikepdf.open(tmp_path / 'fixtures' / fixture) as pdf:
        pdf.docinfo['/Title'] = 'Public test title'
        pdf.save(candidate)
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'report.json'
    assert main(['check', str(candidate), '--profile', 'standard-privacy',
                 '--terms', str(terms), '--out', str(output)]) == expected
    doc = json.loads(output.read_text())['documents'][0]
    assert doc['inspection']['coverage']['completed'] == 2
    fields = next(s for s in doc['inspection']['stages'] if s['stage'] == 'object_fields')
    assert fields['status'] == 'completed'
    evidence = fields['evidence']['inspection']
    assert evidence['scope'] == 'selected_reachable_string_fields_v2'
    assert evidence['strings_inspected'] == sum(evidence['sources'].values())
    assert 'embedded_payloads' in evidence['exclusions']
    assert 'stage_observations' not in doc


def test_standard_scope_rejects_images_and_preserves_blocking_findings(tmp_path):
    import json
    from pdfproof.cli import main
    from test_native_gate import image_pdf
    source = tmp_path / 'mixed.pdf'
    image_pdf(source, mixed=True)
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'report.json'
    assert main(['check', str(source), '--profile', 'standard-privacy',
                 '--terms', str(terms), '--out', str(output)]) == 2
    report = json.loads(output.read_text())
    assert report['policy']['blocking_findings'] is True
    assert report['documents'][0]['page_coverage'][0]['reason'] == 'image_content_not_inspected'


def test_standard_scope_never_promotes_failed_observation():
    document = {'coverage': {'privacy': {'status': 'partial', 'stages': {
        'native_text': {'status': 'completed'},
        'object_fields': {'status': 'partial'}}}}, 'findings': [],
        'stage_observations': {'object_fields': {'status': 'failed', 'reason': 'object_traversal_limit'}}}
    apply_profile(document, 'standard-privacy', 1)
    assert exit_code(evaluate([document])) == 2
    assert document['coverage']['privacy']['stages']['object_fields']['status'] == 'failed'


def test_standard_scope_keeps_native_leak_when_xmp_is_malformed(tmp_path):
    import json
    import pikepdf
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path / 'fixtures')
    source = tmp_path / 'malformed-fields.pdf'
    with pikepdf.open(tmp_path / 'fixtures' / 'defective.pdf') as pdf:
        pdf.Root.Metadata = pdf.make_stream(b'<broken>')
        pdf.save(source, fix_metadata_version=False)
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    output = tmp_path / 'report.json'
    assert main(['check', str(source), '--profile', 'standard-privacy',
                 '--terms', str(terms), '--out', str(output)]) == 2
    report = json.loads(output.read_text())
    assert report['policy']['blocking_findings'] is True
    doc = report['documents'][0]
    assert doc['coverage']['privacy']['stages']['object_fields']['status'] == 'failed'
    assert doc['inspection']['coverage']['percentage'] < 100
    assert 'SYNTHETIC-ID-4826' not in output.read_text()
