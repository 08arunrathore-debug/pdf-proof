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
