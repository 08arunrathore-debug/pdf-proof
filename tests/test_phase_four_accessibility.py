"""Unsupported tag patterns must remain specific and visible to reviewers."""
import json
import subprocess
import sys

import pikepdf
import pytest

from spike.fixtures import generate


@pytest.mark.parametrize('contents,reason', [
    (b'/P <</MCID 0>> BDC /Span <</MCID 1>> BDC (PRIVATE BLOCK) Tj EMC EMC',
     'nested_mcids_unsupported'),
    (b'/P <</MCID 0>> BDC (PRIVATE BLOCK) Tj EMC /P <</MCID 0>> BDC (PRIVATE BLOCK) Tj EMC',
     'repeated_marked_content'),
    (b'/P <</MCID 0>> BDC /Span <</ActualText (PRIVATE BLOCK)>> BDC EMC EMC',
     'ambiguous_replacement_text'),
])
def test_unsupported_tag_reason_reaches_json_html_and_approval(tmp_path, contents, reason):
    generate(tmp_path)
    candidate = tmp_path / 'unsupported.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(contents)
        pdf.save(candidate)
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([
        sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate),
        '--checks', 'accessibility', '--baseline', str(tmp_path / 'approved.pdf'),
        '--out', str(report), '--html', str(html),
    ], capture_output=True, check=False)
    assert result.returncode == 2
    document = json.loads(report.read_text())['documents'][0]
    assert document['reading_order']['status'] == reason
    assert document['reading_order']['sequence'] is None
    assert document['coverage']['accessibility']['stages']['reading_order'] == {
        'status': 'failed', 'reason': reason,
    }
    assert not any(f['rule_id'] == 'A11Y-ORDER-001' for f in document['findings'])
    assert reason in html.read_text()
    assert 'PRIVATE BLOCK' not in report.read_text() + html.read_text() + result.stderr.decode()
    approval = tmp_path / 'approval.json'
    result = subprocess.run([
        sys.executable, '-m', 'pdfproof.cli', 'approve-baseline', str(candidate),
        '--out', str(approval), '--confirm-approved',
    ], capture_output=True, check=False)
    assert result.returncode == 2 and not approval.exists()
