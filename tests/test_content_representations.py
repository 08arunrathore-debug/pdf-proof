"""Paired synthetic representation ground truth; no customer PDFs are modified."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pikepdf
import pypdfium2 as pdfium
import pytest

from pdfproof.appearances import native_appearance
from pdfproof.object_fields import object_strings, safe_xml

from spike.content_fixtures import TERM, appearance, make_pdf


@pytest.mark.parametrize('kind,source,exit_code', [
    ('normal', 'annotation_appearance_text', 1),
    ('invisible', 'annotation_appearance_text', 1),
    ('clipped', 'annotation_appearance_text', 1),
    ('offpage', 'annotation_appearance_text', 1),
    ('split', 'annotation_appearance_text', 1),
    ('nested', 'annotation_appearance_text', 1),
    ('states', 'annotation_appearance_text', 1),
    ('actual', 'annotation_appearance_actual_text', 1),
    ('mixed-image', 'annotation_appearance_text', 2),
    ('xmp', 'xmp_mixed_text', 1),
    ('optional', 'optional_content_name', 2),
])
@pytest.mark.parametrize('leaking', [False, True])
def test_paired_representations_through_cli(tmp_path, kind, source, exit_code, leaking):
    candidate = tmp_path / 'candidate.pdf'
    make_pdf(candidate, TERM if leaking else 'Public document token', kind=kind)
    before = hashlib.sha256(candidate.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'; terms.write_text(TERM)
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate),
               '--profile', 'standard-privacy', '--terms', str(terms),
               '--out', str(report), '--html', str(html)]
    result = subprocess.run(command, capture_output=True)
    expected = exit_code if leaking else 2 if exit_code==2 else 0
    assert result.returncode == expected, result.stderr
    data = json.loads(report.read_text())
    document = data['documents'][0]
    found = [f for f in document['findings'] if f['rule_id']=='PRIV-TERM-001']
    assert bool(found) == leaking
    if leaking:
        match = next(f for f in found if f['source']==source)
        assert 'bounds' not in match or match['bounds'] is None
        assert match['page'] == (None if kind in ('xmp', 'optional') else 1)
        if source.startswith('annotation_appearance'):
            ref = match['object_reference']
            assert ref['role']=='inspected_container' and ref['page']==1
            with pikepdf.open(candidate) as pdf:
                assert isinstance(pdf.get_object((ref['object_number'], ref['generation'])), pikepdf.Stream)
    stage = next(s for s in document['inspection']['stages'] if s['stage']=='object_fields')
    assert stage['evidence']['inspection']['scope']=='selected_reachable_string_fields_v2'
    if kind in ('normal','split','nested','states','actual'):
        rep = stage['evidence']['inspection']['representations'][0]
        assert rep['content_inspected'] is True and rep['object_present'] is True
        assert rep['status']=='completed'
    if kind=='mixed-image':
        rep = stage['evidence']['inspection']['representations'][0]
        assert rep['status']=='partial' and rep['content_inspected'] is True
        assert rep['reason']=='appearance_image_content_not_inspected'
    if kind=='optional':
        rep = stage['evidence']['inspection']['representations'][0]
        assert rep['metadata_inspected'] is True and rep['content_inspected'] is False
        assert rep['status']=='unsupported'
    assert TERM not in report.read_text() + html.read_text()
    assert TERM.encode() not in result.stdout + result.stderr
    assert hashlib.sha256(candidate.read_bytes()).hexdigest()==before


def test_appearance_is_separate_from_native_page_text(tmp_path):
    path = tmp_path / 'candidate.pdf'; make_pdf(path, TERM)
    with pdfium.PdfDocument(path) as pdf:
        page = pdf[0]; text = page.get_textpage()
        try:
            assert TERM not in text.get_text_range()
        finally:
            text.close(); page.close()
    with pikepdf.open(path) as pdf:
        assert ('annotation_appearance_text', 1, TERM) in list(object_strings(pdf))


def test_appearance_limits_preserve_prior_strings_and_fail_closed():
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        page.obj.Annots=pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.Stamp,
             AP=pikepdf.Dictionary(N=appearance(pdf, TERM))) for _ in range(3)])
        errors, families = [], []
        values=list(object_strings(pdf, max_appearances=1, on_error=errors.append, on_family=families.append))
        assert ('annotation_appearance_text', 1, TERM) in values
        assert errors and all(e=='appearance_count_limit' for e in errors)
        assert next(f for f in families if f['family']=='annotation_appearances')['status']=='failed'


def test_appearance_copy_limit_and_bad_bounds_are_safe(monkeypatch):
    with pikepdf.Pdf.new() as pdf:
        stream=appearance(pdf, TERM)
        monkeypatch.setattr('pdfproof.appearances.MAX_SERIALIZED', 16)
        with pytest.raises(ValueError, match='serialization limit'):
            native_appearance(stream)
        stream.BBox=pikepdf.Array([0,0,0,0])
        with pytest.raises(ValueError, match='bounds'):
            native_appearance(stream)


def test_deep_xml_is_rejected_before_mixed_content_traversal():
    with pytest.raises(ValueError, match='unsupported XML'):
        safe_xml(('<x>'*70 + TERM + '</x>'*70).encode())


def test_malformed_appearance_metadata_does_not_hide_native_match(tmp_path):
    from pdfproof.cli import main
    candidate=tmp_path/'candidate.pdf'
    make_pdf(candidate, TERM)
    with pikepdf.open(candidate, allow_overwriting_input=True) as pdf:
        # This edit constructs the authored fixture, before inspection.
        pdf.pages[0].obj.Annots[0].AP.N.Metadata=pdf.make_stream(b'<broken>')
        pdf.save(candidate)
    before=hashlib.sha256(candidate.read_bytes()).hexdigest()
    terms=tmp_path/'terms.txt';terms.write_text(TERM)
    output=tmp_path/'report.json';html=tmp_path/'report.html'
    assert main(['check',str(candidate),'--profile','standard-privacy','--terms',str(terms),
                 '--out',str(output),'--html',str(html)])==2
    document=json.loads(output.read_text())['documents'][0]
    assert any(f['source']=='annotation_appearance_text' for f in document['findings'])
    field=next(s for s in document['inspection']['stages'] if s['stage']=='object_fields')
    assert field['status']=='failed'
    assert TERM not in output.read_text()+html.read_text()
    assert hashlib.sha256(candidate.read_bytes()).hexdigest()==before


def test_bad_appearance_does_not_suppress_next_independent_appearance():
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        bad=appearance(pdf, 'Public');bad.BBox=pikepdf.Array([0,0,0,0])
        good=appearance(pdf, TERM)
        page.obj.Annots=pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.Stamp,
             AP=pikepdf.Dictionary(N=s)) for s in (bad,good)])
        errors, reps=[],[]
        found=list(object_strings(pdf,on_error=errors.append,on_representation=reps.append))
        assert ('annotation_appearance_text',1,TERM) in found
        assert errors==['object_fields_unresolved']
        assert [r['status'] for r in reps]==['failed','completed']


def test_context_reference_resets_for_unrelated_values():
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        page.obj.Annots=pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.Stamp,
              AP=pikepdf.Dictionary(N=appearance(pdf,TERM)))])
        group=pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG,Name=pikepdf.String('Public layer')))
        pdf.Root.OCProperties=pikepdf.Dictionary(OCGs=pikepdf.Array([group]))
        context=[]
        rows=list(object_strings(pdf,on_value_reference=context.append))
        assert len(context)==len(rows)
        assert context[-1] is None and rows[-1][0]=='optional_content_name'


def encoded_font(pdf, codepoint):
    from spike.content_fixtures import font
    value=font()
    value.ToUnicode=pdf.make_stream(('''/CIDInit /ProcSet findresource begin
12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Synthetic def /CMapType 2 def
1 begincodespacerange <00> <FF> endcodespacerange
1 beginbfchar <41> <''' + codepoint + '''> endbfchar
endcmap CMapName currentdict /CMap defineresource pop end end''').encode())
    return value


@pytest.mark.parametrize('mode,expected', [('exact',1),('normalized',1)])
def test_pdfium_ligature_expansion_in_appearance(tmp_path,mode,expected):
    from pdfproof.cli import main
    path=tmp_path/'candidate.pdf';make_pdf(path,'Public')
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        stream=pdf.pages[0].obj.Annots[0].AP.N
        stream.Resources.Font.F1=encoded_font(pdf,'FB03')
        stream.write(b'BT /F1 12 Tf 10 50 Td (A) Tj ET')
        pdf.save(path)
    terms=tmp_path/'terms.txt';terms.write_text('ffi')
    output=tmp_path/'report.json';html=tmp_path/'report.html'
    assert main(['check',str(path),'--profile','standard-privacy','--terms',str(terms),
                 '--match',mode,'--out',str(output),'--html',str(html)])==expected
    findings=json.loads(output.read_text())['documents'][0]['findings']
    assert bool(findings)==bool(expected)
    if expected:
        assert findings[0]['source']=='annotation_appearance_text'
        assert 'Stored-content object reference' in html.read_text()
        assert 'Sensitive term found in stored PDF content' in html.read_text()


def test_bidirectional_native_text_is_explicitly_incomplete(tmp_path):
    from pdfproof.cli import main
    path=tmp_path/'candidate.pdf'
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        page.obj.Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=encoded_font(pdf,'05D0')))
        page.obj.Contents=pdf.make_stream(b'BT /F1 12 Tf 10 50 Td (A) Tj ET')
        pdf.save(path)
    terms=tmp_path/'terms.txt';terms.write_text('\u05d0',encoding='utf-8')
    output=tmp_path/'report.json'
    assert main(['check',str(path),'--profile','native-text','--terms',str(terms),
                 '--out',str(output)])==2
    document=json.loads(output.read_text())['documents'][0]
    assert any(f['source']=='page_text' for f in document['findings'])
    assert {'page':1,'reason':'bidirectional_text_mapping_not_verified'} in document['page_coverage']
    assert '\u05d0' not in output.read_text()


def test_unregistered_optional_layer_does_not_become_verified_absence(tmp_path):
    from pdfproof.cli import main
    candidate=tmp_path/'candidate.pdf';make_pdf(candidate,'Public',kind='optional')
    with pikepdf.open(candidate,allow_overwriting_input=True) as pdf:
        pdf.Root.OCProperties.OCGs=pikepdf.Array([])
        pdf.save(candidate)
    terms=tmp_path/'terms.txt';terms.write_text(TERM)
    output=tmp_path/'report.json'
    assert main(['check',str(candidate),'--profile','standard-privacy','--terms',str(terms),
                 '--out',str(output)])==2
    document=json.loads(output.read_text())['documents'][0]
    evidence=next(s for s in document['inspection']['stages'] if s['stage']=='object_fields')['evidence']['inspection']
    assert evidence['absence_verified'] is False
    assert evidence['representations'][0]['content_inspected'] is False


@pytest.mark.parametrize('mode,expected', [('exact',0),('normalized',1)])
def test_appearance_casefolding_is_opt_in(tmp_path,mode,expected):
    from pdfproof.cli import main
    path=tmp_path/'candidate.pdf';make_pdf(path,'Public')
    with pikepdf.open(path,allow_overwriting_input=True) as pdf:
        stream=pdf.pages[0].obj.Annots[0].AP.N
        stream.Resources.Font.F1.Encoding=pikepdf.Name.WinAnsiEncoding
        stream.write(b'BT /F1 12 Tf 10 50 Td (Stra\337e) Tj ET')
        assert native_appearance(stream)[0]=='Stra\u00dfe'
        pdf.save(path)
    terms=tmp_path/'terms.txt';terms.write_text('STRASSE')
    output=tmp_path/'report.json'
    assert main(['check',str(path),'--profile','standard-privacy','--terms',str(terms),
                 '--match',mode,'--out',str(output)])==expected
    assert 'STRASSE' not in output.read_text()


def test_xmp_mixed_content_does_not_join_independent_rdf_values():
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        pdf.Root.Metadata=pdf.make_stream(b'<x><value>SYNTHETIC-</value><value>AP-7924</value></x>')
        assert not any(TERM in value for _,_,value in object_strings(pdf))


def test_representation_reporting_cap_does_not_hide_incomplete_content(tmp_path):
    from pdfproof.cli import main
    path=tmp_path/'candidate.pdf';make_pdf(path,'Public',kind='optional')
    with pikepdf.open(path,allow_overwriting_input=True) as pdf:
        groups=pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG,
                Name=pikepdf.String('Public layer'))) for _ in range(270)])
        pdf.Root.OCProperties.OCGs=groups
        pdf.save(path)
    terms=tmp_path/'terms.txt';terms.write_text(TERM)
    output=tmp_path/'report.json'
    assert main(['check',str(path),'--profile','standard-privacy','--terms',str(terms),
                 '--out',str(output)])==2
    document=json.loads(output.read_text())['documents'][0]
    evidence=next(s for s in document['inspection']['stages'] if s['stage']=='object_fields')['evidence']['inspection']
    assert len(evidence['representations'])==256
    assert evidence['representations_truncated'] is True
    assert evidence['sources']['optional_content_name']==270
    assert evidence['status']=='partial' and evidence['absence_verified'] is False


@pytest.mark.parametrize('kind', ['annotation','structure','xobject','appearance'])
@pytest.mark.parametrize('leaking',[False,True])
def test_associated_file_reference_contexts_without_payload_inspection(tmp_path,kind,leaking):
    from pdfproof.cli import main
    from pdfproof.inventory import attachments
    from spike.content_fixtures import font
    path=tmp_path/'candidate.pdf'
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        page.obj.Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font()))
        page.obj.Contents=pdf.make_stream(b'BT /F1 12 Tf 10 50 Td (Public content) Tj ET')
        payload=pdf.make_stream((TERM+'-PAYLOAD-EXCLUDED').encode())
        spec=pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Filespec,
            UF=pikepdf.String(TERM if leaking else 'Public filename'),
            EF=pikepdf.Dictionary(F=payload)))
        if kind=='annotation':
            page.obj.Annots=pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.Text,AF=pikepdf.Array([spec]))])
        elif kind=='structure':
            pdf.Root.StructTreeRoot=pdf.make_indirect(pikepdf.Dictionary(K=pikepdf.Array([
                pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.P,AF=pikepdf.Array([spec])))])))
        else:
            stream=appearance(pdf,'Public appearance');stream.AF=pikepdf.Array([spec])
            if kind=='xobject':
                # Reachable but not painted: presence is independent of visibility.
                page.obj.Resources.XObject=pikepdf.Dictionary(Unpainted=stream)
            else:
                page.obj.Annots=pikepdf.Array([pikepdf.Dictionary(Subtype=pikepdf.Name.Stamp,
                    AP=pikepdf.Dictionary(N=stream))])
        inventory=attachments(pdf)
        assert inventory['embedded_file_contents_inspected'] is False
        pdf.save(path)
    before=hashlib.sha256(path.read_bytes()).hexdigest()
    terms=tmp_path/'terms.txt';terms.write_text(TERM)
    output=tmp_path/'report.json';html=tmp_path/'report.html'
    assert main(['check',str(path),'--profile','standard-privacy','--terms',str(terms),
                 '--out',str(output),'--html',str(html)])==(1 if leaking else 0)
    document=json.loads(output.read_text())['documents'][0]
    assert any(f['source']=='attachment_filename' for f in document['findings'])==leaking
    assert document['inventory']['embedded_file_contents_inspected'] is False
    assert sum(document['inventory']['embedded_references_by_source'].values())==1
    assert TERM not in output.read_text()+html.read_text()
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before


def test_inherited_resource_reference_fields_are_inspected():
    from pdfproof.inventory import attachments
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        layer=pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG,Name=pikepdf.String(TERM)))
        page.obj.Parent.Resources=pikepdf.Dictionary(Properties=pikepdf.Dictionary(Layer=layer))
        del page.obj['/Resources']
        page.obj.Contents=pdf.make_stream(b'/OC /Layer BDC EMC')
        reps=[]
        assert ('optional_content_name',1,TERM) in list(object_strings(pdf,on_representation=reps.append))
        assert reps[0]['status']=='unsupported'
        assert attachments(pdf)['embedded_file_contents_inspected'] is False
        assert '/Resources' not in page.obj


@pytest.mark.parametrize('kind,reason', [('missing-font','appearance_font_resources_unresolved'),
    ('postscript','appearance_xobject_type_not_supported'),
    ('inline-image','appearance_image_content_not_inspected')])
def test_appearance_representations_cannot_silently_disappear(kind,reason):
    with pikepdf.Pdf.new() as pdf:
        stream=appearance(pdf,'Public')
        if kind=='missing-font':
            stream.Resources=pikepdf.Dictionary()
        elif kind=='postscript':
            child=pdf.make_stream(b'Public opaque program');child.Subtype=pikepdf.Name.PS
            stream.Resources.XObject=pikepdf.Dictionary(External=child)
            stream.write(stream.read_bytes()+b' /External Do')
        else:
            stream.write(stream.read_bytes()+b' q BI /W 1 /H 1 /BPC 8 /CS /G ID \x00 EI Q')
        _,issues=native_appearance(stream)
        assert reason in issues


def test_each_match_references_its_original_appearance_container(tmp_path):
    path=tmp_path/'candidate.pdf'
    make_pdf(path,'Public')
    with pikepdf.open(path,allow_overwriting_input=True) as pdf:
        page=pdf.pages[0]
        second=pdf.make_indirect(pikepdf.Dictionary(Subtype=pikepdf.Name.Stamp,
            AP=pikepdf.Dictionary(N=appearance(pdf,TERM))))
        page.obj.Annots.append(second)
        pdf.save(path)
    with pikepdf.open(path) as pdf:
        expected=pdf.pages[0].obj.Annots[1].AP.N.objgen
        references=[]
        values=list(object_strings(pdf,on_value_reference=references.append))
        matched=[ref for row,ref in zip(values,references) if row[0]=='annotation_appearance_text' and TERM in row[2]]
        assert len(matched)==1
        assert (matched[0]['object_number'],matched[0]['generation'])==expected


def test_appearance_operator_and_depth_guards():
    with pikepdf.Pdf.new() as pdf:
        stream=appearance(pdf,'Public')
        stream.write(b'q Q '*5100)
        with pytest.raises(ValueError,match='traversal limit'):
            native_appearance(stream)
        stream=appearance(pdf,'Public')
        for _ in range(12):
            outer=pdf.make_stream(b'/Inner Do')
            outer.Subtype=pikepdf.Name.Form
            outer.BBox=pikepdf.Array([0,0,250,100])
            outer.Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Inner=stream))
            stream=outer
        with pytest.raises(ValueError,match='traversal limit'):
            native_appearance(stream)


def test_authored_fixture_manifest_matches_committed_files():
    from spike.content_fixtures import CASES
    directory=Path('fixtures/content-cases')
    manifest=json.loads((directory/'manifest.json').read_text())
    assert len(manifest['cases'])==2*len(CASES)
    for row in manifest['cases']:
        assert hashlib.sha256((directory/row['file']).read_bytes()).hexdigest()==row['sha256']
        assert row['source']==CASES[row['representation']][0]
