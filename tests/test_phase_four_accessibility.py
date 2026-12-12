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


def test_widget_object_references_map_to_verified_page(tmp_path):
    from spike.inspect import tagged_sequence
    from pdfproof.order import compare_order
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    widget = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget, FT=pikepdf.Name.Tx,
        T=pikepdf.String('synthetic-field'), V=pikepdf.String('synthetic-private-value'),
        Rect=pikepdf.Array([20, 20, 150, 40])))
    page.obj.Annots = pikepdf.Array([widget])
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([widget]))
    objr = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=widget, Pg=page.obj)
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Array([objr]))
    source = tmp_path / 'form.pdf'
    pdf.save(source)
    sequence = tagged_sequence(source)
    assert len(sequence) == 1 and sequence[0]['page'] == 1 and sequence[0]['kind'] == 'widget'
    changes, refs, classification, _ = compare_order(source, source, max_bytes=1000000, max_pages=10)
    assert not changes and classification == 'unchanged'
    assert 'widget' in refs[0]
    assert 'synthetic-private-value' not in json.dumps(refs)
    # A declared page must agree with the annotation's verified membership.
    other = pdf.add_blank_page()
    pdf.Root.StructTreeRoot.K[0].Pg = other.obj
    pdf.save(tmp_path / 'ambiguous.pdf')
    with pytest.raises(ValueError, match='unresolved widget page'):
        tagged_sequence(tmp_path / 'ambiguous.pdf')
    pdf.close()


def test_unsupported_objr_is_not_silently_omitted(tmp_path):
    from spike.inspect import tagged_sequence
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    annotation = pdf.make_indirect(pikepdf.Dictionary(Subtype=pikepdf.Name.Link))
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Array([
        pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annotation, Pg=page.obj)]))
    source = tmp_path / 'link.pdf'
    pdf.save(source)
    with pytest.raises(ValueError, match='unsupported object reference'):
        tagged_sequence(source)
    pdf.close()


@pytest.mark.parametrize('middle', [
    b'/Span <</ActualText (replacement)>> BDC (glyphs) Tj EMC',
    b'/Span <</ActualText (replacement)>> BDC /Span BMC [(glyphs)] TJ EMC EMC',
    b'/Span <</ActualText (replace)>> BDC (a) Tj EMC /Span <</ActualText (ment)>> BDC (b) Tj EMC',
])
def test_nested_replacement_preserves_surrounding_text(tmp_path, middle):
    from spike.inspect import tagged_sequence
    generate(tmp_path)
    source = tmp_path / 'replacement.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'/P <</MCID 0>> BDC (before) Tj ' + middle + b' (after) Tj EMC')
        # Keep a single verified structure reference for this synthetic stream.
        pdf.Root.StructTreeRoot.K = pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.P,
            Pg=pdf.pages[0].obj, K=0)
        pdf.save(source)
    sequence = tagged_sequence(source)
    assert len(sequence) == 1
    assert sequence[0]['text'] == 'beforereplacementafter'
    assert sequence[0]['page'] == 1 and sequence[0]['mcid'] == 0


def test_outer_replacement_takes_precedence(tmp_path):
    from spike.inspect import tagged_sequence
    generate(tmp_path)
    source = tmp_path / 'outer.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'/P <</MCID 0 /ActualText (outer)>> BDC '
            b'/Span <</ActualText (inner)>> BDC (glyphs) Tj EMC EMC')
        pdf.Root.StructTreeRoot.K = pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.P,
            Pg=pdf.pages[0].obj, K=0)
        pdf.save(source)
    assert tagged_sequence(source)[0]['text'] == 'outer'


def test_nested_replacement_external_object_remains_unresolved(tmp_path):
    from spike.inspect import tagged_sequence
    generate(tmp_path)
    source = tmp_path / 'external.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'/P <</MCID 0>> BDC /Span <</ActualText (replacement)>> BDC '
            b'(glyphs) Tj /Unknown Do EMC EMC')
        pdf.save(source)
    with pytest.raises(ValueError, match='unsupported replacement text'):
        tagged_sequence(source)


def test_uri_link_objr_is_page_verified_and_evidence_is_masked(tmp_path):
    from spike.inspect import tagged_sequence
    from pdfproof.order import compare_order
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page()
    link = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot,
        Subtype=pikepdf.Name.Link, Rect=pikepdf.Array([10, 20, 90, 40]),
        A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String('https://example.invalid/SYNTHETIC-PRIVATE'))))
    page.obj.Annots = pikepdf.Array([link])
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Array([
        pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=link, Pg=page.obj)]))
    source = tmp_path / 'uri.pdf'; pdf.save(source)
    assert tagged_sequence(source)[0]['kind'] == 'link'
    changes, refs, classification, _ = compare_order(source, source, max_bytes=1000000, max_pages=10)
    assert not changes and classification == 'unchanged'
    assert refs[0]['page'] == 1 and refs[0]['annotation']
    assert 'SYNTHETIC-PRIVATE' not in json.dumps(refs)
    other = pdf.add_blank_page()
    other.obj.Annots = pikepdf.Array([link])
    pdf.save(source)
    with pytest.raises(ValueError, match='unresolved annotation page mapping'):
        tagged_sequence(source)
    pdf.close()


@pytest.mark.parametrize('mode', ['artifact', 'single', 'multiple'])
def test_replacement_wrapper_maps_only_unambiguous_tagged_content(tmp_path, mode):
    from spike.inspect import tagged_sequence
    generate(tmp_path)
    source = tmp_path / 'wrapper.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        if mode == 'artifact':
            contents = (b'/Artifact BMC /Span <</ActualText (PRIVATE ARTIFACT)>> BDC '
                        b'(glyphs) Tj EMC EMC /P <</MCID 0>> BDC (logical) Tj EMC')
        elif mode == 'single':
            contents = (b'/Span <</ActualText (logical)>> BDC /P <</MCID 0>> BDC '
                        b'(glyphs) Tj EMC EMC')
        else:
            contents = (b'/Span <</ActualText (ambiguous)>> BDC /P <</MCID 0>> BDC '
                        b'(one) Tj EMC /P <</MCID 1>> BDC (two) Tj EMC EMC')
        pdf.pages[0].obj.Contents = pdf.make_stream(contents)
        pdf.Root.StructTreeRoot.K = pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
            S=pikepdf.Name.P, Pg=pdf.pages[0].obj, K=0)
        pdf.save(source)
    if mode == 'multiple':
        with pytest.raises(ValueError, match='unresolved replacement text mapping'):
            tagged_sequence(source)
    else:
        sequence = tagged_sequence(source)
        assert len(sequence) == 1 and sequence[0]['text'] == 'logical'


def test_mixed_image_text_block_is_ordered_without_exporting_content(tmp_path):
    from spike.inspect import tagged_sequence
    from pdfproof.order import compare_order
    pdf = pikepdf.Pdf.new(); page = pdf.add_blank_page()
    image = pdf.make_stream(b'\x00\x00\x00')
    image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
    image.Width, image.Height = 1, 1
    image.BitsPerComponent, image.ColorSpace = 8, pikepdf.Name.DeviceRGB
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
    page.obj.Contents = pdf.make_stream(b'/P <</MCID 0>> BDC /Im Do (PRIVATE-CAPTION) Tj EMC')
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
        S=pikepdf.Name.P, Pg=page.obj, K=0))
    source = tmp_path / 'mixed.pdf'; pdf.save(source); pdf.close()
    sequence = tagged_sequence(source)
    assert sequence[0]['kind'] == 'mixed'
    pieces = json.loads(sequence[0]['text'])
    assert [piece[0] for piece in pieces] == ['image', 'text']
    changes, refs, classification, _ = compare_order(source, source, max_bytes=1000000, max_pages=10)
    assert not changes and classification == 'unchanged'
    assert 'PRIVATE-CAPTION' not in json.dumps(refs)


def test_vector_only_block_has_bounded_fingerprint(tmp_path):
    from spike.inspect import tagged_sequence
    from pdfproof.order import compare_order
    pdf = pikepdf.Pdf.new(); page = pdf.add_blank_page()
    page.obj.Contents = pdf.make_stream(b'/Figure <</MCID 0>> BDC 10 10 50 50 re f EMC /P <</MCID 1>> BDC q Q EMC')
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
        S=pikepdf.Name.Figure, Pg=page.obj, K=pikepdf.Array([0, 1])))
    source = tmp_path / 'vector.pdf'; pdf.save(source); pdf.close()
    sequence = tagged_sequence(source)
    assert len(sequence) == 1 and sequence[0]['kind'] == 'graphic'
    assert len(sequence[0]['text']) == 64 and sequence[0]['mcid'] == 0
    assert compare_order(source, source, max_bytes=1000000, max_pages=10)[2] == 'unchanged'
    with pytest.raises(ValueError, match='content limit'):
        tagged_sequence(source, max_operators=2)


def test_named_internal_link_keeps_destination_out_of_evidence(tmp_path):
    from spike.inspect import tagged_sequence
    from pdfproof.order import compare_order
    pdf = pikepdf.Pdf.new(); page = pdf.add_blank_page()
    link = pdf.make_indirect(pikepdf.Dictionary(Subtype=pikepdf.Name.Link,
        Rect=pikepdf.Array([0, 0, 100, 20]),
        A=pikepdf.Dictionary(S=pikepdf.Name.GoTo, D=pikepdf.String('PRIVATE-DESTINATION'))))
    page.obj.Annots = pikepdf.Array([link])
    pdf.Root.StructTreeRoot = pikepdf.Dictionary(K=pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=link, Pg=page.obj))
    source = tmp_path / 'destination.pdf'; pdf.save(source); pdf.close()
    assert tagged_sequence(source)[0]['kind'] == 'link'
    refs = compare_order(source, source, max_bytes=1000000, max_pages=10)[1]
    assert 'PRIVATE-DESTINATION' not in json.dumps(refs)
