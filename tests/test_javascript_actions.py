"""Static JavaScript action text is searched without executing document code."""
import hashlib
import json

import pikepdf

from pdfproof.cli import main
from pdfproof.object_fields import object_strings


TERMS = (
    'catalog-action-canary-281',
    'next-action-canary-442',
    'name-tree-canary-603',
    'page-action-canary-719',
    'annotation-action-canary-834',
    'field-action-canary-956',
    'stream-action-canary-175',
)
NAME_TREE_KEY = 'javascript-tree-key-canary-266'
PAGE_EVENT_KEY = 'additional-event-key-canary-391'
EXTERNAL_TERMS = (
    'external-uri-canary-417',
    'remote-file-canary-528',
    'remote-destination-canary-639',
    'launch-parameter-canary-741',
)


def js_action(pdf, text):
    return pdf.make_indirect(pikepdf.Dictionary(
        S=pikepdf.Name.JavaScript,
        JS=pikepdf.String(text),
    ))


def make_action_pdf(path):
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page()
        catalog_action = js_action(pdf, TERMS[0])
        catalog_action.Next = js_action(pdf, TERMS[1])
        pdf.Root.OpenAction = catalog_action
        named_action = js_action(pdf, TERMS[2])
        pdf.Root.Names = pikepdf.Dictionary(JavaScript=pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String(NAME_TREE_KEY), named_action])))
        page.obj.AA = pikepdf.Dictionary(O=js_action(pdf, TERMS[3]),
                                         **{PAGE_EVENT_KEY: js_action(pdf, 'Public event action')})
        page.obj.Annots = pikepdf.Array([pikepdf.Dictionary(
            Subtype=pikepdf.Name.Text,
            Rect=pikepdf.Array([10, 10, 20, 20]),
            A=js_action(pdf, TERMS[4]),
        )])
        field = pikepdf.Dictionary(FT=pikepdf.Name.Tx, T=pikepdf.String('script-field'),
                                   AA=pikepdf.Dictionary(V=js_action(pdf, TERMS[5])))
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([pdf.make_indirect(field)]))
        stream_action = pdf.make_indirect(pikepdf.Dictionary(
            S=pikepdf.Name.JavaScript,
            JS=pdf.make_stream(TERMS[6].encode('utf-8')),
        ))
        page.obj.AA.U = stream_action
        pdf.save(path)


def test_reachable_static_actions_are_found_and_reported_as_partial(tmp_path):
    candidate = tmp_path / 'candidate.pdf'
    make_action_pdf(candidate)
    before = hashlib.sha256(candidate.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join((*TERMS, NAME_TREE_KEY, PAGE_EVENT_KEY)), encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'

    result = main(['check', str(candidate), '--profile', 'standard-privacy',
                   '--terms', str(terms), '--out', str(report), '--html', str(html)])

    assert result == 2
    serialized = report.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    document = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
    matches = [finding for finding in document['findings']
               if finding['rule_id'] == 'PRIV-TERM-001']
    assert {finding['term_index'] for finding in matches} == set(range(1, len(TERMS) + 3))
    assert {finding['source'] for finding in matches} == {
        'javascript_action', 'javascript_name_tree_key', 'javascript_action_event'
    }
    assert all(finding['page'] in (None, 1) for finding in matches)
    inspection = next(stage for stage in document['inspection']['stages']
                      if stage['stage'] == 'object_fields')['evidence']['inspection']
    assert inspection['scope'] == 'selected_reachable_string_fields_v4'
    assert any(family['family'] == 'javascript_actions' and family['status'] == 'partial'
               for family in inspection['families'])
    assert 'javascript_source_not_executed' in serialized
    assert all(term not in serialized for term in TERMS)
    assert hashlib.sha256(candidate.read_bytes()).hexdigest() == before


def test_action_cycles_are_bounded_and_static_match_survives():
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        action = js_action(pdf, TERMS[0])
        action.Next = action
        pdf.Root.OpenAction = action
        errors, families = [], []
        values = list(object_strings(pdf, on_error=errors.append, on_family=families.append))

    assert ('javascript_action', None, TERMS[0]) in values
    assert not errors
    assert next(family for family in families if family['family'] == 'javascript_actions')['status'] == 'partial'


def test_external_action_targets_are_scanned_without_following_or_executing(tmp_path, capsys):
    path = tmp_path / 'external-actions.pdf'
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page()
        page.obj.Annots = pikepdf.Array([
            pikepdf.Dictionary(Subtype=pikepdf.Name.Link,
                A=pikepdf.Dictionary(S=pikepdf.Name.URI,
                                     URI=pikepdf.String('https://example.invalid/' + EXTERNAL_TERMS[0]))),
            pikepdf.Dictionary(Subtype=pikepdf.Name.Link,
                A=pikepdf.Dictionary(S=pikepdf.Name.GoToR,
                    F=pikepdf.String(EXTERNAL_TERMS[1]),
                    D=pikepdf.Array([pikepdf.String(EXTERNAL_TERMS[2])]))),
            pikepdf.Dictionary(Subtype=pikepdf.Name.Link,
                A=pikepdf.Dictionary(S=pikepdf.Name.Launch,
                    Win=pikepdf.Dictionary(F=pikepdf.String('viewer.exe'),
                                           P=pikepdf.String(EXTERNAL_TERMS[3])))),
        ])
        pdf.save(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()

    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(EXTERNAL_TERMS), encoding='utf-8')
    output = tmp_path / 'report.json'
    status = main(['check', str(path), '--profile', 'standard-privacy',
                   '--terms', str(terms), '--out', str(output)])
    document = json.loads(output.read_text(encoding='utf-8'))['documents'][0]
    matches = [finding for finding in document['findings']
               if finding['rule_id'] == 'PRIV-TERM-001']
    assert status == 2
    assert {finding['term_index'] for finding in matches} == {1, 2, 3, 4}
    inspection = next(stage for stage in document['inspection']['stages']
                      if stage['stage'] == 'object_fields')['evidence']['inspection']
    external = next(family for family in inspection['families']
                    if family['family'] == 'external_actions')
    assert external['status'] == 'partial'
    assert external['reason'] == 'unsupported_representations_remain'
    serialized = output.read_text(encoding='utf-8')
    assert 'external_action_target_not_followed' in serialized
    assert all(term not in serialized for term in EXTERNAL_TERMS)
    assert all(term not in capsys.readouterr().out for term in EXTERNAL_TERMS)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
