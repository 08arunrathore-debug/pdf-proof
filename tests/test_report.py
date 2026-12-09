"""The review presentation must retain coverage and escape all evidence."""
import json
from pathlib import Path

import pytest

from pdfproof.report import render_html


def report():
    return json.loads((Path(__file__).resolve().parent.parent / 'docs/sample-native-text.json').read_text())


@pytest.mark.parametrize('status,headline', [
    ('passed', 'Declared checks completed'),
    ('blocked', 'Blocking findings need attention'),
    ('incomplete', 'Coverage needs attention'),
])
def test_policy_is_distinct_from_finding_count(status, headline):
    data = report()
    data['policy']['status'] = status
    html = render_html(data)
    assert headline in html
    assert f'data-policy="{status}"' in html
    assert 'No findings reported.' in html
    assert 'Check coverage before interpreting this result.' in html
    assert '<script' not in html and '<link' not in html
    assert '<main id="main"' in html and 'Skip to report' in html
    assert 'href="#findings-1"' in html and 'href="#coverage-1"' in html
    assert 'http://127.0.0.1' not in html
    assert '<caption>Module and stage coverage</caption>' in html
    assert 'scope="col"' in html and 'scope="row"' in html


def test_untrusted_nested_evidence_is_escaped_and_input_unchanged():
    data = report()
    attack = '<svg onload=alert(1)>'
    data['documents'][0]['findings'] = [{
        'rule_id': attack, 'module': attack, 'result_type': 'review', 'severity': attack,
        'source': attack, 'page': None, 'description': attack, 'action': attack,
        'classification': attack, 'changes': [{'change': attack,
            'before': [{'page': attack, 'mcid': attack, 'stream': attack}], 'after': []}],
        'bounds': [[attack, 0, 1, 1]],
    }]
    original = json.dumps(data)
    html = render_html(data)
    assert attack not in html and '&lt;svg onload=alert(1)&gt;' in html
    assert 'Approved export' in html and 'Candidate export' in html
    assert 'Geometry alone does not prove final visibility' in html
    assert json.dumps(data) == original
