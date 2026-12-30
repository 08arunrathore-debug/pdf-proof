import hashlib
import json
import subprocess
import sys

from spike.fixtures import generate


def test_batch_continues_and_reports_incomplete(tmp_path):
    generate(tmp_path)
    bad = tmp_path / 'bad.pdf'
    bad.write_bytes(b'not a pdf')
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.glob('*.pdf')}
    out = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path),
                             '--checks', 'privacy', '--include-input-paths', '--out', str(out)], capture_output=True)
    assert result.returncode == 2
    docs = json.loads(out.read_text())['documents']
    assert len(docs) == 5
    failed = next(d for d in docs if d['file'].endswith('bad.pdf'))
    assert failed['error'] == 'unreadable_or_invalid_pdf'
    valid = next(d for d in docs if d['file'].endswith('approved.pdf'))
    assert valid['sha256'] == before['approved.pdf']
    assert valid['inventory']['pages'] == 1
    assert valid['coverage']['privacy']['status'] == 'partial'
    assert valid['coverage']['accessibility'] == {'status': 'skipped', 'reason': 'not_requested'}
    assert before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.glob('*.pdf')}


def test_refuses_to_overwrite_input(tmp_path):
    generate(tmp_path)
    path = tmp_path / 'approved.pdf'
    before = path.read_bytes()
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--out', str(path)], capture_output=True)
    assert result.returncode == 2
    assert path.read_bytes() == before


def test_known_term_is_masked_and_found_under_overlay(tmp_path):
    from spike.fixtures import SECRET

    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET + '\n', encoding='utf-8')
    out = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'defective.pdf'),
                             '--checks', 'privacy', '--terms', str(terms), '--out', str(out)], capture_output=True)
    assert result.returncode == 2
    assert SECRET.encode() not in result.stdout + result.stderr + out.read_bytes()
    document = json.loads(out.read_text())['documents'][0]
    assert document['coverage']['privacy']['status'] == 'partial'
    finding = document['findings'][0]
    assert (finding['rule_id'], finding['page'], finding['source'], finding['count']) == ('PRIV-TERM-001', 1, 'page_text', 1)


def test_empty_terms_file_fails_without_leaking_content(tmp_path):
    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n')
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--terms', str(terms), '--out', str(tmp_path / 'report.json')], capture_output=True)
    assert result.returncode == 2
    assert not (tmp_path / 'report.json').exists()


def test_selected_object_fields_are_inspected_without_leaking_values(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'objects.pdf'
    secrets = ['secret-info-123', 'secret-comment-234', 'secret-form-345', 'secret-actual-456']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.docinfo['/Title'] = pikepdf.String(secrets[0])
        page = pdf.pages[0]
        page.obj.Annots = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
            Rect=pikepdf.Array([0, 0, 10, 10]), Contents=pikepdf.String(secrets[1])))])
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([pdf.make_indirect(
            pikepdf.Dictionary(FT=pikepdf.Name.Tx, V=pikepdf.String(secrets[2])))]))
        pdf.Root.StructTreeRoot.K[0].ActualText = pikepdf.String(secrets[3])
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(secrets), encoding='utf-8')
    report = tmp_path / 'out.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    data = report.read_text()
    assert all(secret not in data and secret.encode() not in result.stderr for secret in secrets)
    findings = json.loads(data)['documents'][0]['findings']
    for source, index, page in [('document_info', 1, None), ('annotation_contents', 2, 1),
                                ('form_value', 3, None), ('structure_actual_text', 4, None)]:
        assert any(f['source'] == source and f['term_index'] == index and f['page'] == page for f in findings)


def test_marked_content_actualtext_inline_and_named(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'marked.pdf'
    secrets = ['synthetic-inline-394', 'synthetic-named-952']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Resources.Properties = pikepdf.Dictionary(
            Named=pikepdf.Dictionary(ActualText=pikepdf.String(secrets[1])))
        page.obj.Contents = pdf.make_stream(
            b'/Span <</ActualText (synthetic-inline-394)>> BDC EMC\n/Span /Named BDC EMC')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(secrets), encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    data = report.read_text()
    assert all(secret not in data and secret.encode() not in result.stderr for secret in secrets)
    findings = json.loads(data)['documents'][0]['findings']
    assert {f['term_index'] for f in findings if f['source'] == 'marked_content_actual_text' and f['page'] == 1} == {1, 2}


def test_unresolved_marked_content_properties_fail_inspection(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'unresolved.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(b'/Span /Missing BDC EMC')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('synthetic-value', encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    document = json.loads(report.read_text())['documents'][0]
    assert document['coverage']['privacy']['status'] == 'partial'
    assert document['coverage']['privacy']['stages']['object_fields'] == {'status': 'failed', 'reason': 'object_fields_unresolved'}


def test_normalized_matching_is_opt_in_and_masked(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'normalized.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.docinfo['/Title'] = pikepdf.String('Secret  Straße\u00a0ＡＢＣ')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    secret = 'secret strasse abc'
    terms.write_text(secret, encoding='utf-8')
    report = tmp_path / 'report.json'
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
               '--terms', str(terms), '--out', str(report)]
    subprocess.run(command, capture_output=True, check=False)
    assert not json.loads(report.read_text())['documents'][0]['findings']
    result = subprocess.run(command + ['--match', 'normalized'], capture_output=True, check=False)
    assert result.returncode == 2
    data = report.read_text()
    assert secret not in data and secret.encode() not in result.stderr
    findings = json.loads(data)['documents'][0]['findings']
    assert any(f['source'] == 'document_info' and f['count'] == 1 and f['match_mode'] == 'normalized' for f in findings)


def test_whitespace_only_normalized_term_is_rejected(tmp_path):
    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('   \n', encoding='utf-8')
    output = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--checks', 'privacy', '--terms', str(terms), '--match', 'normalized',
                             '--out', str(output)], capture_output=True)
    assert result.returncode == 2
    assert not output.exists()


def test_contact_discovery_repeated_across_pages_is_masked_and_review_only(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'contacts.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        first = pdf.pages[0]
        first.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 72 700 Td (Public@Example.org +1 212-555-0199) Tj ET')
        page = pdf.add_blank_page(page_size=(612, 792))
        page.obj.Resources = first.obj.Resources
        page.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 72 700 Td (public@example.org +1 212-555-0199) Tj ET')
        pdf.save(path)
    report = tmp_path / 'out.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--out', str(report)], capture_output=True)
    assert result.returncode == 2  # incomplete coverage, not a contact-policy block
    data = report.read_text()
    assert 'example.org' not in data.lower() and '555-0199' not in data
    findings = json.loads(data)['documents'][0]['findings']
    for kind in ('email', 'phone'):
        matches = [f for f in findings if f.get('pattern') == kind]
        assert [f['page'] for f in matches] == [1, 2]
        assert len({f['occurrence_group'] for f in matches}) == 1
        assert all(f['result_type'] == 'review' and f['severity'] == 'info' and f['count'] == 1 for f in matches)


def test_html_escapes_paths_and_matches_json_findings(tmp_path):
    from spike.fixtures import SECRET, make_fixture

    pdf = tmp_path / 'document & review.pdf'
    make_fixture(pdf, covered=True)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET, encoding='utf-8')
    report = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    result = subprocess.run(
        [sys.executable, '-m', 'pdfproof.cli', 'check', str(pdf), '--checks', 'privacy',
         '--terms', str(terms), '--include-input-paths', '--out', str(report), '--html', str(html)],
        capture_output=True,
    )
    assert result.returncode == 2
    output = html.read_text()
    doc = json.loads(report.read_text())['documents'][0]
    assert 'document &amp; review.pdf' in output
    assert SECRET not in output and SECRET not in report.read_text()
    assert f'Findings: {len(doc["findings"])}.' in output
    for finding in doc['findings']:
        assert finding['rule_id'] in output and finding['severity'] in output and finding['source'] in output
    for check in doc['coverage'].values():
        assert check['status'] in output and check['reason'] in output


def test_html_refuses_input_overwrite(tmp_path):
    generate(tmp_path)
    pdf = tmp_path / 'approved.pdf'
    before = pdf.read_bytes()
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(pdf), '--out', str(tmp_path / 'out.json'),
                             '--html', str(pdf)], capture_output=True)
    assert result.returncode == 2 and pdf.read_bytes() == before
    assert not (tmp_path / 'out.json').exists()


def test_empty_native_text_and_link_inventory_are_reported(tmp_path):
    import pikepdf

    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(100, 100))
    page.obj.Annots = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=pikepdf.Array([0, 0, 10, 10])))])
    path = tmp_path / 'empty.pdf'
    pdf.save(path)
    pdf.close()
    report = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', 'accessibility', '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(report.read_text())['documents'][0]
    assert doc['inventory']['link_annotations'] == 1
    assert doc['inventory']['embedded_file_contents_inspected'] is False
    assert doc['page_coverage'] == [{'page': 1, 'reason': 'no_native_text_ocr_disabled'}]
    assert 'no_native_text_ocr_disabled' in html.read_text()
    assert doc['coverage']['privacy']['reason'] == 'not_requested'


def test_accessibility_document_findings_are_independent(tmp_path):
    import pikepdf

    path = tmp_path / 'untagged.pdf'
    pdf = pikepdf.Pdf.new()
    pdf.add_blank_page(page_size=(100, 100))
    pdf.save(path)
    pdf.close()
    output = tmp_path / 'out.json'
    base = [sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--out', str(output)]
    accessibility = subprocess.run(base + ['--checks', 'accessibility'], capture_output=True)
    assert accessibility.returncode == 2
    doc = json.loads(output.read_text())['documents'][0]
    assert {f['rule_id'] for f in doc['findings']} == {'A11Y-LANG-001', 'A11Y-TAGS-001'}
    assert all(f['page'] is None and f['source'] == 'document_catalog' for f in doc['findings'])
    assert doc['coverage']['accessibility']['status'] == 'partial'
    privacy = subprocess.run(base + ['--checks', 'privacy'], capture_output=True)
    assert privacy.returncode == 2
    doc = json.loads(output.read_text())['documents'][0]
    assert not any(f['module'] == 'accessibility' for f in doc['findings'])
    assert doc['coverage']['accessibility']['reason'] == 'not_requested'


def test_tagged_language_fixture_has_no_structure_preview_findings(tmp_path):
    generate(tmp_path)
    output = tmp_path / 'out.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--checks', 'accessibility', '--out', str(output)], capture_output=True)
    assert result.returncode == 2
    assert not json.loads(output.read_text())['documents'][0]['findings']


def test_exact_page_match_has_normalized_bounds(tmp_path):
    from spike.fixtures import SECRET, generate

    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET, encoding='utf-8')
    report = tmp_path / 'report.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'defective.pdf'),
                    '--checks', 'privacy', '--terms', str(terms), '--out', str(report)], capture_output=True)
    finding = next(f for f in json.loads(report.read_text())['documents'][0]['findings'] if f['source'] == 'page_text')
    assert len(finding['bounds']) == 1
    x0, y0, x1, y1 = finding['bounds'][0]
    assert 0.10 < x0 < x1 < 0.37 and 0.16 < y0 < y1 < 0.21
    assert SECRET not in report.read_text()


def test_html_escapes_untrusted_report_text():
    from pdfproof.report import render_html

    attack = '<img src=x onerror=alert(1)>'
    report = {'schema_version': '0.1', 'documents': [{'file': attack, 'coverage': {}, 'findings': []}]}
    result = render_html(report)
    assert attack not in result
    assert '&lt;img src=x onerror=alert(1)&gt;' in result


def test_reading_order_baseline_detects_swapped_tags_without_text_leak(tmp_path):
    generate(tmp_path)
    report = tmp_path / 'out.json'
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'order-swapped.pdf'),
               '--checks', 'accessibility', '--baseline', str(tmp_path / 'approved.pdf'), '--out', str(report)]
    result = subprocess.run(command, capture_output=True)
    assert result.returncode == 2
    data = report.read_text()
    assert 'First paragraph' not in data and 'Second paragraph' not in data
    doc = json.loads(data)['documents'][0]
    assert doc['reading_order']['status'] == 'compared'
    finding = next(f for f in doc['findings'] if f['rule_id'] == 'A11Y-ORDER-001')
    assert finding['changes'] and all('page' in block and 'mcid' in block for change in finding['changes'] for block in change['before'] + change['after'])
    command[4] = str(tmp_path / 'corrected.pdf')
    subprocess.run(command, capture_output=True)
    assert not any(f['rule_id'] == 'A11Y-ORDER-001' for f in json.loads(report.read_text())['documents'][0]['findings'])


def test_missing_order_baseline_reports_unresolved(tmp_path):
    generate(tmp_path)
    report = tmp_path / 'out.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--checks', 'accessibility', '--baseline', str(tmp_path / 'missing.pdf'),
                             '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    assert json.loads(report.read_text())['documents'][0]['reading_order']['status'] == 'baseline_unavailable'


def test_xmp_and_nested_form_actualtext_are_inspected(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'metadata.pdf'
    secrets = ['synthetic-xmp-123', 'synthetic-form-456']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.Root.Metadata = pdf.make_stream(b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/" dc:title="synthetic-xmp-123"/></rdf:RDF></x:xmpmeta>')
        page = pdf.pages[0]
        form = pdf.make_stream(b'/Span <</ActualText (synthetic-form-456)>> BDC EMC')
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = pikepdf.Array([0, 0, 100, 100])
        page.obj.Resources.XObject = pikepdf.Dictionary(Fm=form)
        page.obj.Contents = pdf.make_stream(b'/Fm Do')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(secrets), encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    data = report.read_text()
    assert all(secret not in data and secret.encode() not in result.stderr for secret in secrets)
    findings = json.loads(data)['documents'][0]['findings']
    assert any(f['source'] == 'xmp_metadata' and f['term_index'] == 1 for f in findings)
    assert any(f['source'] == 'marked_content_actual_text' and f['term_index'] == 2 and f['page'] == 1 for f in findings)


def test_embedded_file_inventory_in_reports_without_attachment_content(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'attached.pdf'
    private = 'attachment-secret-492'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        stream = pdf.make_stream(private.encode())
        fs = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Filespec, EF=pikepdf.Dictionary(F=stream)))
        pdf.Root.AF = pikepdf.Array([fs])
        pdf.save(path)
    report = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                    '--out', str(report), '--html', str(html)], capture_output=True)
    document = json.loads(report.read_text())['documents'][0]
    assert document['inventory']['attachments_present'] is True
    assert document['inventory']['embedded_references_by_source']['catalog_associated'] == 1
    assert document['inventory']['embedded_file_contents_inspected'] is False
    assert private not in report.read_text() and private not in html.read_text()
    assert 'catalog_associated' in html.read_text()


def test_attachment_metadata_terms_are_masked_and_payload_is_not_scanned(tmp_path):
    import pikepdf

    generate(tmp_path)
    path = tmp_path / 'attachments.pdf'
    values = ['tree-key-secret-872', 'file-name-secret-432',
              'description-secret-564', 'payload-secret-981']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        stream = pdf.make_stream(values[3].encode())
        fs = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Filespec, F=pikepdf.String(values[1]),
            Desc=pikepdf.String(values[2]), EF=pikepdf.Dictionary(F=stream)))
        pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String(values[0]), fs])))
        pdf.pages[0].obj.AF = pikepdf.Array([fs])
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(values), encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path),
                             '--checks', 'privacy', '--terms', str(terms),
                             '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(report.read_text())['documents'][0]
    findings = doc['findings']
    assert any(f['source'] == 'attachment_name_tree_key' and f['term_index'] == 1 for f in findings)
    assert any(f['source'] == 'attachment_filename' and f['term_index'] == 2 and f['page'] == 1 for f in findings)
    assert any(f['source'] == 'attachment_description' and f['term_index'] == 3 for f in findings)
    assert not any(f.get('term_index') == 4 for f in findings)
    assert doc['inventory']['embedded_file_contents_inspected'] is False
    assert all(v not in report.read_text() and v not in html.read_text() and
               v.encode() not in result.stdout + result.stderr for v in values)


def test_annotation_metadata_and_array_form_values_are_masked(tmp_path):
    import pikepdf

    generate(tmp_path)
    values = ['author-token-893', 'subject-token-342', 'choice-token-778']
    pdf_path = tmp_path / 'fields.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Annots = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text, Rect=pikepdf.Array([0, 0, 10, 10]),
            T=pikepdf.String(values[0]), Subj=pikepdf.String(values[1])))])
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
            FT=pikepdf.Name.Ch, V=pikepdf.Array([pikepdf.String(values[2])]))) ]))
        pdf.save(pdf_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('\n'.join(values), encoding='utf-8')
    output = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(pdf_path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(output)], capture_output=True)
    assert result.returncode == 2
    text = output.read_text()
    assert all(value not in text and value.encode() not in result.stderr for value in values)
    findings = json.loads(text)['documents'][0]['findings']
    for source, index in [('annotation_author', 1), ('annotation_subject', 2), ('form_value', 3)]:
        assert any(f['source'] == source and f['term_index'] == index for f in findings)


def test_terms_in_input_path_are_not_reported(tmp_path):
    from spike.fixtures import SECRET, make_fixture
    path = tmp_path / (SECRET + '.pdf')
    make_fixture(path, covered=True)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET, encoding='utf-8')
    report = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--terms', str(terms),
                             '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    assert SECRET not in report.read_text() and SECRET not in html.read_text()
    assert json.loads(report.read_text())['documents'][0]['file'] == 'Document 1'


def test_report_is_withheld_when_term_matches_boilerplate(tmp_path):
    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('privacy', encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--terms', str(terms), '--out', str(report)], capture_output=True)
    assert result.returncode == 2 and not report.exists()
    assert b'privacy' not in result.stderr


def test_stage_coverage_is_visible_in_both_reports(tmp_path):
    generate(tmp_path)
    report = tmp_path / 'report.json'
    html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--checks', 'privacy', '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(report.read_text())['documents'][0]
    stages = doc['coverage']['privacy']['stages']
    assert stages['native_text']['status'] == 'completed'
    assert stages['object_fields'] == {'status': 'skipped', 'reason': 'no_terms_supplied'}
    assert doc['coverage']['privacy']['status'] == 'partial'
    for stage, record in stages.items():
        assert stage in html.read_text() and record['reason'] in html.read_text()


def test_normalized_page_match_has_bounds_when_index_mapping_is_safe(tmp_path):
    from spike.fixtures import generate
    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('synthetic-id-4826', encoding='utf-8')
    out = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'defective.pdf'),
                             '--checks', 'privacy', '--terms', str(terms), '--match', 'normalized',
                             '--out', str(out)], capture_output=True)
    assert result.returncode == 2
    finding = next(f for f in json.loads(out.read_text())['documents'][0]['findings'] if f['source'] == 'page_text')
    assert finding['bounds'] and len(finding['bounds']) == 1


def test_image_without_native_text_has_specific_reason(tmp_path):
    import pikepdf
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(100, 100))
    image = pdf.make_stream(bytes([0, 0, 0]))
    image.Type = pikepdf.Name.XObject
    image.Subtype = pikepdf.Name.Image
    image.Width = 1
    image.Height = 1
    image.ColorSpace = pikepdf.Name.DeviceRGB
    image.BitsPerComponent = 8
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
    page.obj.Contents = pdf.make_stream(b'q 100 0 0 100 0 0 cm /Im Do Q')
    path = tmp_path / 'image.pdf'
    pdf.save(path); pdf.close()
    out = tmp_path / 'report.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                    '--out', str(out)], capture_output=True)
    doc = json.loads(out.read_text())['documents'][0]
    assert doc['page_coverage'] == [{'page': 1, 'reason': 'no_native_text_image_detected_ocr_disabled'}]


def test_covered_term_produces_confirmed_and_review_findings(tmp_path):
    from spike.fixtures import SECRET, generate
    generate(tmp_path)
    terms = tmp_path / 'terms.txt'
    terms.write_text(SECRET, encoding='utf-8')
    report = tmp_path / 'out.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'defective.pdf'),
                    '--checks', 'privacy', '--terms', str(terms), '--out', str(report)], capture_output=True)
    doc = json.loads(report.read_text())['documents'][0]
    assert any(f['rule_id'] == 'PRIV-TERM-001' and f['result_type'] == 'confirmed_match' for f in doc['findings'])
    assert any(f['rule_id'] == 'PRIV-OVERLAY-001' and f['result_type'] == 'review' for f in doc['findings'])
    assert doc['coverage']['privacy']['status'] == 'partial'
    policy = json.loads(report.read_text())['policy']
    assert policy['status'] == 'incomplete' and policy['blocking_findings']


def test_reading_order_sequence_reports_block_references(tmp_path):
    generate(tmp_path)
    report = tmp_path / 'out.json'
    html = tmp_path / 'out.html'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'order-swapped.pdf'),
                    '--checks', 'accessibility', '--baseline', str(tmp_path / 'approved.pdf'),
                    '--out', str(report), '--html', str(html)], capture_output=True)
    doc = json.loads(report.read_text())['documents'][0]
    assert doc['reading_order']['sequence'] == [{'page': 1, 'mcid': 1}, {'page': 1, 'mcid': 0}]
    assert 'Tagged sequence' in html.read_text()


def test_approve_baseline_and_detect_later_changes(tmp_path):
    generate(tmp_path)
    baseline = tmp_path / 'approved.pdf'
    approval = tmp_path / 'approved.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'approve-baseline', str(baseline),
                             '--out', str(approval), '--confirm-approved'], capture_output=True)
    assert result.returncode == 0
    assert 'First paragraph' not in approval.read_text()
    report = tmp_path / 'report.json'
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'order-swapped.pdf'),
               '--checks', 'accessibility', '--baseline', str(baseline), '--baseline-approval', str(approval),
               '--out', str(report)]
    subprocess.run(command, capture_output=True)
    assert json.loads(report.read_text())['documents'][0]['reading_order']['approval'] == 'verified'
    baseline.write_bytes((tmp_path / 'order-swapped.pdf').read_bytes())
    subprocess.run(command, capture_output=True)
    doc = json.loads(report.read_text())['documents'][0]
    assert doc['reading_order']['status'] == 'baseline_approval_mismatch'
    assert not any(f['rule_id'] == 'A11Y-ORDER-001' for f in doc['findings'])


def test_order_change_is_distinguished_from_content_edit(tmp_path):
    generate(tmp_path)
    baseline = tmp_path / 'approved.pdf'
    output = tmp_path / 'out.json'
    def inspect(candidate):
        subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate), '--checks', 'accessibility',
                        '--baseline', str(baseline), '--out', str(output)], capture_output=True)
        doc = json.loads(output.read_text())['documents'][0]
        return next(f for f in doc['findings'] if f['rule_id'] == 'A11Y-ORDER-001')
    assert inspect(tmp_path / 'order-swapped.pdf')['classification'] == 'order_changed'
    import pikepdf
    revised = tmp_path / 'revised.pdf'
    with pikepdf.open(baseline) as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(bytes(page.obj.Contents.read_bytes()).replace(b'First paragraph', b'Revised paragraph'))
        pdf.save(revised)
    assert inspect(revised)['classification'] == 'content_or_order_changed'


def test_offpage_invisible_term_is_detected_without_visible_bounds(tmp_path):
    import pikepdf
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(100, 100))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 3 Tr -50 50 Td (OFFPAGE-SECRET-492) Tj ET')
    path = tmp_path / 'offpage.pdf'; pdf.save(path); pdf.close()
    terms = tmp_path / 'terms.txt'; terms.write_text('OFFPAGE-SECRET-492', encoding='utf-8')
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    findings = json.loads(report.read_text())['documents'][0]['findings']
    finding = next(f for f in findings if f['source'] == 'page_text')
    assert finding['count'] == 1 and finding['bounds'] is None
    assert all('OFFPAGE-SECRET-492' not in value for value in (report.read_text(), html.read_text(), result.stderr.decode()))


def test_invisible_onpage_text_has_no_visible_bounds(tmp_path):
    import pikepdf
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=(200, 100))
    page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 3 Tr 20 50 Td (HIDDEN-ID-618) Tj ET')
    path = tmp_path / 'hidden.pdf'; pdf.save(path); pdf.close()
    terms = tmp_path / 'terms.txt'; terms.write_text('HIDDEN-ID-618', encoding='utf-8')
    output = tmp_path / 'out.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                    '--terms', str(terms), '--out', str(output)], capture_output=True)
    finding = next(f for f in json.loads(output.read_text())['documents'][0]['findings'] if f['source'] == 'page_text')
    assert finding['count'] == 1 and finding['bounds'] is None


def test_duplicate_reading_order_anchors_are_explicitly_ambiguous(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'duplicates.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes().replace(b'Second paragraph', b'First paragraph'))
        pdf.save(path)
    report = tmp_path / 'report.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'accessibility',
                    '--baseline', str(path), '--out', str(report)], capture_output=True)
    doc = json.loads(report.read_text())['documents'][0]
    assert doc['reading_order']['status'] == 'compared'
    assert doc['reading_order']['alignment'] == 'page_mcid_assisted'
    assert doc['coverage']['accessibility']['status'] == 'partial'
    assert any(f['rule_id'] == 'A11Y-ORDER-002' for f in doc['findings'])


def test_normalized_match_location_on_large_page(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'long-page.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'BT /F1 0.05 Tf 72 640 Td (' + b'x' * 5000 + b'SYNTHETIC-ID-4826) Tj ET')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('synthetic-id-4826', encoding='utf-8')
    report = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--match', 'normalized', '--out', str(report)], capture_output=True)
    assert result.returncode == 2
    findings = json.loads(report.read_text())['documents'][0]['findings']
    match = next(f for f in findings if f['source'] == 'page_text')
    assert match['bounds'] is not None and len(match['bounds']) == 1


def test_rich_text_stream_finds_terms_split_across_elements(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'comment.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        rich = pdf.make_stream(b'<p>SYNTHETIC-<b>ID-<i>48</i>26</b></p>')
        pdf.pages[0].obj.Annots = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Text,
            Rect=pikepdf.Array([0, 0, 10, 10]), RC=rich))])
        pdf.save(path)
    terms = tmp_path / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    finding = next(f for f in json.loads(report.read_text())['documents'][0]['findings']
                   if f['source'] == 'annotation_rich_text')
    assert finding['page'] == 1 and finding['count'] == 1
    assert all('SYNTHETIC-ID-4826' not in x for x in (report.read_text(), html.read_text(), result.stderr.decode()))


def test_password_protected_pdf_has_distinct_failure_and_batch_continues(tmp_path):
    import pikepdf
    generate(tmp_path)
    root = tmp_path / 'batch'; root.mkdir()
    encrypted = root / 'encrypted.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.save(encrypted, encryption=pikepdf.Encryption(owner='synthetic-owner', user='synthetic-password'))
    (root / 'valid.pdf').write_bytes((tmp_path / 'approved.pdf').read_bytes())
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    result = subprocess.run(
        [sys.executable, '-m', 'pdfproof.cli', 'check', str(root), '--checks', 'privacy',
         '--include-input-paths', '--out', str(report), '--html', str(html)],
        capture_output=True,
    )
    assert result.returncode == 2
    docs = json.loads(report.read_text())['documents']
    failed = next(d for d in docs if d['file'].endswith('encrypted.pdf'))
    assert failed['error'] == 'encrypted_or_password_required'
    assert failed['coverage']['privacy']['reason'] == 'encrypted_or_password_required'
    assert 'encrypted_or_password_required' in html.read_text()
    assert any('inventory' in d for d in docs if d['file'].endswith('valid.pdf'))
    assert b'synthetic-password' not in result.stderr + report.read_bytes() + html.read_bytes()


def test_object_traversal_limit_preserves_native_findings(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'many-operators.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(
            b'q Q\n' * 5001 + b'BT /F1 12 Tf 72 640 Td (SYNTHETIC-ID-4826) Tj ET')
        pdf.save(path)
    terms = tmp_path / 'terms.txt'; terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    doc = json.loads(report.read_text())['documents'][0]
    assert 'error' not in doc
    assert doc['coverage']['privacy']['stages']['object_fields'] == {'status': 'failed', 'reason': 'object_traversal_limit'}
    assert any(f['source'] == 'page_text' and f['result_type'] == 'confirmed_match' for f in doc['findings'])
    assert 'object_traversal_limit' in html.read_text()
    assert all('SYNTHETIC-ID-4826' not in x for x in (report.read_text(), html.read_text(), result.stderr.decode()))


def test_old_baseline_resolver_version_requires_reapproval(tmp_path):
    generate(tmp_path)
    baseline = tmp_path / 'approved.pdf'
    approval = tmp_path / 'approval.json'
    approval.write_text(json.dumps({'schema_version': 1, 'resolver': 'tag-order-v1', 'sha256': '0' * 64}))
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(baseline), '--checks', 'accessibility',
                             '--baseline', str(baseline), '--baseline-approval', str(approval),
                             '--out', str(tmp_path / 'report.json')], capture_output=True)
    assert result.returncode == 2
    assert not (tmp_path / 'report.json').exists()


def test_duplicate_blocks_swap_and_changed_refs_are_handled_conservatively(tmp_path):
    import pikepdf
    generate(tmp_path)
    baseline = tmp_path / 'duplicate-baseline.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes().replace(b'Second paragraph', b'First paragraph'))
        pdf.save(baseline)
    swapped = tmp_path / 'duplicate-swapped.pdf'
    with pikepdf.open(baseline) as pdf:
        kids = pdf.Root.StructTreeRoot.K
        pdf.Root.StructTreeRoot.K = pikepdf.Array([kids[1], kids[0]])
        pdf.save(swapped)
    output = tmp_path / 'out.json'
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(swapped), '--checks', 'accessibility',
               '--baseline', str(baseline), '--out', str(output)]
    subprocess.run(command, capture_output=True)
    doc = json.loads(output.read_text())['documents'][0]
    assert doc['reading_order']['alignment'] == 'page_mcid_assisted'
    assert any(f['rule_id'] == 'A11Y-ORDER-001' and f['classification'] == 'order_changed' for f in doc['findings'])
    assert any(f['rule_id'] == 'A11Y-ORDER-002' and f['result_type'] == 'review' for f in doc['findings'])
    changed = tmp_path / 'renumbered.pdf'
    with pikepdf.open(swapped) as pdf:
        pdf.pages[0].obj.Contents = pdf.make_stream(pdf.pages[0].obj.Contents.read_bytes().replace(b'/MCID 1', b'/MCID 2'))
        pdf.Root.StructTreeRoot.K[0].K = 2
        pdf.save(changed)
    command[4] = str(changed)
    subprocess.run(command, capture_output=True)
    doc = json.loads(output.read_text())['documents'][0]
    assert doc['reading_order']['status'] == 'ambiguous_duplicate_blocks'


def test_duplicate_anchors_with_unrelated_content_edit(tmp_path):
    import pikepdf
    generate(tmp_path)
    baseline = tmp_path / 'repeated-with-edit-baseline.pdf'
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        data = page.obj.Contents.read_bytes().replace(b'Second paragraph', b'First paragraph')
        data += b'\n/P <</MCID 2>> BDC BT /F1 12 Tf 72 600 Td (Unique paragraph) Tj ET EMC'
        page.obj.Contents = pdf.make_stream(data)
        root = pdf.Root.StructTreeRoot
        third = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
            S=pikepdf.Name.P, P=root, Pg=page.obj, K=2))
        root.K.append(third)
        pdf.save(baseline)
    candidate = tmp_path / 'repeated-with-edit-candidate.pdf'
    with pikepdf.open(baseline) as pdf:
        page = pdf.pages[0]
        page.obj.Contents = pdf.make_stream(page.obj.Contents.read_bytes().replace(
            b'Unique paragraph', b'Updated paragraph'))
        pdf.save(candidate)
    output = tmp_path / 'report.json'
    subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(candidate),
                    '--checks', 'accessibility', '--baseline', str(baseline),
                    '--out', str(output)], capture_output=True)
    doc = json.loads(output.read_text())['documents'][0]
    assert doc['reading_order']['alignment'] == 'page_mcid_assisted'
    assert any(f['rule_id'] == 'A11Y-ORDER-001' and
               f['classification'] == 'content_or_order_changed' for f in doc['findings'])
    assert any(f['rule_id'] == 'A11Y-ORDER-002' and f['result_type'] == 'review' for f in doc['findings'])


def test_v3_approval_requires_reapproval_under_v4(tmp_path):
    generate(tmp_path)
    approval = tmp_path / 'approval.json'
    approval.write_text(json.dumps({'schema_version': 1, 'resolver': 'tag-order-v3', 'sha256': '0' * 64}))
    output = tmp_path / 'report.json'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(tmp_path / 'approved.pdf'),
                             '--checks', 'accessibility', '--baseline', str(tmp_path / 'approved.pdf'),
                             '--baseline-approval', str(approval), '--out', str(output)], capture_output=True)
    assert result.returncode == 2
    assert not output.exists()


def test_v2_approval_requires_reapproval_under_v3(tmp_path):
    generate(tmp_path)
    baseline = tmp_path / 'approved.pdf'
    approval = tmp_path / 'approval.json'
    approval.write_text(json.dumps({'schema_version': 1, 'resolver': 'tag-order-v2', 'sha256': '0' * 64}))
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(baseline), '--checks', 'accessibility',
                             '--baseline', str(baseline), '--baseline-approval', str(approval),
                             '--out', str(tmp_path / 'out.json')], capture_output=True)
    assert result.returncode == 2 and not (tmp_path / 'out.json').exists()


def test_link_and_bookmark_values_are_checked_without_exposing_terms(tmp_path):
    import pikepdf
    generate(tmp_path)
    path = tmp_path / 'links.pdf'
    values = ['link-secret-481', 'bookmark-secret-792', 'target-secret-527']
    with pikepdf.open(tmp_path / 'approved.pdf') as pdf:
        page = pdf.pages[0]
        link = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link,
            Rect=pikepdf.Array([0, 0, 10, 10]), A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String(values[0]))))
        page.obj.Annots = pikepdf.Array([link])
        root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Outlines))
        bookmark = pdf.make_indirect(pikepdf.Dictionary(Title=pikepdf.String(values[1]), Parent=root,
            A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String(values[2]))))
        root.First = root.Last = bookmark
        pdf.Root.Outlines = root
        pdf.save(path)
    terms = tmp_path / 'terms.txt'; terms.write_text('\n'.join(values), encoding='utf-8')
    report = tmp_path / 'report.json'; html = tmp_path / 'report.html'
    result = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'check', str(path), '--checks', 'privacy',
                             '--terms', str(terms), '--out', str(report), '--html', str(html)], capture_output=True)
    assert result.returncode == 2
    text, markup = report.read_text(), html.read_text()
    assert all(value not in text and value not in markup and value.encode() not in result.stderr for value in values)
    findings = json.loads(text)['documents'][0]['findings']
    for source, index in [('link_uri', 1), ('bookmark_title', 2), ('bookmark_uri', 3)]:
        assert any(f['source'] == source and f['term_index'] == index for f in findings)


def test_page_and_nested_form_xmp_are_inspected_and_masked(tmp_path):
    import pikepdf
    import json
    from pdfproof.engine import inspect_file
    secret = 'SYNTHETIC-NESTED-XMP-3862'
    source = tmp_path / 'metadata.pdf'
    pdf = pikepdf.Pdf.new(); page = pdf.add_blank_page()
    xml = ('<metadata><value>' + secret + '</value></metadata>').encode()
    page.obj.Metadata = pdf.make_stream(xml)
    form = pdf.make_stream(b'')
    form.Type, form.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
    form.BBox = pikepdf.Array([0, 0, 10, 10]); form.Metadata = pdf.make_stream(xml)
    page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm=form))
    page.obj.Contents = pdf.make_stream(b'/Fm Do')
    pdf.save(source); pdf.close()
    result = inspect_file(source, {'privacy'}, terms=[secret])
    findings = [f for f in result['findings'] if f.get('source') == 'xmp_metadata']
    assert sum(f['count'] for f in findings) == 2
    assert all(f['page'] == 1 and not f.get('bounds') for f in findings)
    assert secret not in json.dumps(result)
