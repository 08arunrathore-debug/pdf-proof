"""Real object and absence evidence must stay bounded and content-free."""
import json

import pikepdf

from pdfproof.object_fields import object_strings


def test_empty_selected_families_have_verified_scoped_absence():
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        families, refs = [], []
        assert list(object_strings(pdf, on_family=families.append, on_reference=refs.append)) == []
        assert len(families) == 11
        assert all(f['status'] == 'skipped' and f['applicable'] is False for f in families)
        assert all(f['presence_check_completed'] for f in families)
        assert all(f['reason'] == 'no_selected_strings_observed' for f in families)
        assert all(f['duration_seconds'] >= 0 for f in families)
        assert '/Info' not in pdf.trailer


def test_annotation_object_reference_is_real_and_contains_no_content(tmp_path):
    source = tmp_path / 'annotated.pdf'
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page()
        annotation = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
            Rect=pikepdf.Array([0, 0, 20, 20]), Contents=pikepdf.String('PRIVATE-5279')))
        page.obj.Annots = pikepdf.Array([annotation])
        pdf.save(source)
    with pikepdf.open(source) as pdf:
        expected = pdf.pages[0].obj.Annots[0].objgen
        families, refs = [], []
        values = list(object_strings(pdf, on_family=families.append, on_reference=refs.append))
        assert ('annotation_contents', 1, 'PRIVATE-5279') in values
        ref = next(r for r in refs if r['source'] == 'annotation_contents')
        assert (ref['object_number'], ref['generation']) == expected
        assert ref['page'] == 1
        assert ref['role'] == 'inspected_container'
        assert 'PRIVATE-5279' not in json.dumps([families, refs])
        annotation_family = next(f for f in families if f['family'] == 'annotations')
        assert annotation_family['applicable'] is True
        assert annotation_family['strings_inspected'] == 1


def test_malformed_xmp_is_unknown_not_verified_absence():
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        pdf.Root.Metadata = pdf.make_stream(b'<broken>')
        families, errors = [], []
        list(object_strings(pdf, on_family=families.append, on_error=errors.append))
        xmp = next(f for f in families if f['family'] == 'xmp')
        assert xmp['status'] == 'failed'
        assert xmp['applicable'] is None
        assert xmp['presence_check_completed'] is False
        assert errors == ['object_fields_unresolved']


def test_scoped_absence_excludes_only_verified_optional_content(tmp_path):
    import hashlib
    from pdfproof.cli import main
    source = tmp_path / 'native.pdf'
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page()
        page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
        page.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 20 200 Td (Public content) Tj ET')
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text('CANARY-UNPRESENT-52649', encoding='utf-8')
    output, html = tmp_path / 'out.json', tmp_path / 'out.html'
    assert main(['check', str(source), '--profile', 'standard-privacy', '--terms', str(terms),
                 '--out', str(output), '--html', str(html)]) == 0
    doc = json.loads(output.read_text())['documents'][0]
    stage = next(s for s in doc['inspection']['stages'] if s['stage'] == 'object_fields')
    assert stage['requested'] is True
    assert stage['applicable'] is False
    assert stage['evidence']['inspection']['absence_verified'] is True
    assert doc['inspection']['coverage']['required'] == 1
    assert doc['inspection']['coverage']['not_applicable'] == 1
    assert 'Not applicable: absence verified' in html.read_text()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_reference_evidence_is_bounded_and_resolves_to_original_objects(tmp_path):
    import hashlib
    from pdfproof.cli import main
    from spike.fixtures import generate
    generate(tmp_path / 'fixtures')
    source = tmp_path / 'many.pdf'
    with pikepdf.open(tmp_path / 'fixtures' / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Annots = pikepdf.Array([
            pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
                Rect=pikepdf.Array([0, 0, 10, 10]), Contents=pikepdf.String('Review note')))
            for _ in range(300)])
        pdf.save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text('CANARY-UNPRESENT-52649', encoding='utf-8')
    output = tmp_path / 'report.json'
    assert main(['check', str(source), '--profile', 'standard-privacy', '--terms', str(terms),
                 '--out', str(output)]) == 0
    doc = json.loads(output.read_text())['documents'][0]
    fields = next(s for s in doc['inspection']['stages'] if s['stage'] == 'object_fields')
    evidence = fields['evidence']['inspection']
    assert len(fields['affected_objects']) == evidence['reference_limit'] == 256
    assert evidence['references_truncated'] is True
    assert evidence['sources']['annotation_contents'] == 300
    with pikepdf.open(source) as pdf:
        for ref in fields['affected_objects']:
            assert pdf.get_object((ref['object_number'], ref['generation'])).objgen == (ref['object_number'], ref['generation'])
    assert 'Review note' not in output.read_text()
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
