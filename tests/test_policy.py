from pdfproof.policy import evaluate, exit_code


def doc(status, findings=()):
    return {'coverage': {'privacy': {'status': status}}, 'findings': list(findings)}


def test_exit_precedence_and_thresholds():
    leak = {'result_type': 'confirmed_match', 'severity': 'high', 'source': 'page_text'}
    review = {'result_type': 'review', 'severity': 'info', 'source': 'page_text'}
    assert exit_code(evaluate([doc('completed')])) == 0
    assert exit_code(evaluate([doc('completed', [leak])])) == 1
    assert exit_code(evaluate([doc('completed', [leak]), doc('partial')])) == 2
    assert exit_code(evaluate([doc('completed', [review])], 'info')) == 0
    assert exit_code(evaluate([doc('completed', [leak])], 'critical')) == 0


def test_unknown_and_unexplained_skipped_coverage_fail_closed():
    for status in ('unsupported', 'skipped', 'unknown', 'not_requested', None):
        assert exit_code(evaluate([doc(status)])) == 2
    assert exit_code(evaluate([{'coverage': {}, 'findings': []}])) == 2


def test_unrequested_module_does_not_influence_gate():
    document = doc('completed')
    document['coverage']['accessibility'] = {'status': 'skipped', 'reason': 'not_requested'}
    assert exit_code(evaluate([document])) == 0


def test_required_stage_failure_overrides_completed_module_and_retains_blocking():
    leak = {'result_type': 'confirmed_match', 'severity': 'high'}
    for status in ('failed', 'partial', 'unsupported', 'skipped', 'unknown'):
        document = doc('completed', [leak])
        document['coverage']['privacy'].update(
            required_stages=['native_text'],
            stages={'native_text': {'status': status, 'reason': 'test_condition'}})
        policy = evaluate([document])
        assert exit_code(policy) == 2
        assert policy['blocking_findings'] is True
        assert document['findings'] == [leak]


def test_missing_required_stage_is_incomplete():
    document = doc('completed')
    document['coverage']['privacy'].update(required_stages=['native_text'], stages={})
    assert exit_code(evaluate([document])) == 2


def test_scope_exclusions_and_contradictory_legacy_stage_results():
    document = doc('completed')
    document['coverage']['privacy']['stages'] = {
        'native_text': {'status': 'completed'},
        'ocr': {'status': 'skipped', 'reason': 'outside_selected_scope'}}
    assert exit_code(evaluate([document])) == 0
    document['coverage']['privacy']['stages']['native_text']['status'] = 'failed'
    assert exit_code(evaluate([document])) == 2


def test_findings_from_unrequested_module_do_not_block_selected_checks():
    document = doc('completed', [{'module': 'accessibility', 'source': 'verapdf',
                                  'severity': 'high'}])
    document['coverage']['accessibility'] = {'status': 'skipped', 'reason': 'not_requested'}
    assert exit_code(evaluate([document])) == 0
    assert len(document['findings']) == 1
