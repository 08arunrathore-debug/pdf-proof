"""Static XFA values are searched without executing document form logic."""
import hashlib
import json

import pikepdf

from pdfproof.cli import main
from pdfproof.object_fields import object_strings

TERM = 'SYNTHETIC-XFA-3379'


def xfa_pdf(path, *, malformed=False):
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        if malformed:
            packet = pdf.make_stream(
                b'<!DOCTYPE data [<!ENTITY secret "' + TERM.encode() +
                b'">]><data>&secret;</data>')
        else:
            packet = pdf.make_stream(
                ('<xfa:datasets xmlns:xfa="urn:xfa"><xfa:data><record '
                 f'private="{TERM}"><value>{TERM}</value></record></xfa:data></xfa:datasets>').encode())
        template = pdf.make_stream(
            b'<template><field name="control" /></template>')
        xdp_open = pdf.make_stream(
            b'<?xml version="1.0"?><xdp:xdp xmlns:xdp="urn:xdp">')
        xdp_close = pdf.make_stream(b'</xdp:xdp>')
        pdf.Root.AcroForm = pikepdf.Dictionary(
            Fields=pikepdf.Array(),
            XFA=pikepdf.Array([
                pikepdf.String('xdp:xdp'), xdp_open,
                pikepdf.String('template'), template,
                pikepdf.String('datasets'), packet,
                pikepdf.String('</xdp:xdp>'), xdp_close,
            ]))
        pdf.save(path)


def test_xfa_packet_values_are_found_and_keep_dynamic_coverage_partial(tmp_path, capsys):
    candidate = tmp_path / 'xfa.pdf'
    xfa_pdf(candidate)
    before = hashlib.sha256(candidate.read_bytes()).hexdigest()
    terms = tmp_path / 'terms.txt'
    terms.write_text(TERM, encoding='utf-8')
    report, html = tmp_path / 'report.json', tmp_path / 'report.html'

    assert main(['check', str(candidate), '--profile', 'standard-privacy',
                 '--terms', str(terms), '--out', str(report), '--html', str(html)]) == 2
    document = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
    findings = [item for item in document['findings']
                if item['rule_id'] == 'PRIV-TERM-001' and item['source'].startswith('xfa_')]
    assert {item['source'] for item in findings} == {'xfa_attribute', 'xfa_value'}
    assert all(item['page'] is None for item in findings)
    inspection = next(stage for stage in document['inspection']['stages']
                      if stage['stage'] == 'object_fields')['evidence']['inspection']
    family = next(item for item in inspection['families'] if item['family'] == 'xfa_forms')
    assert family['status'] == 'partial'
    assert family['reason'] == 'unsupported_representations_remain'
    evidence = report.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
    assert 'xfa_dynamic_rendering_not_evaluated' in evidence
    assert TERM not in evidence
    assert TERM not in capsys.readouterr().out
    assert hashlib.sha256(candidate.read_bytes()).hexdigest() == before


def test_malformed_xfa_xml_fails_closed_without_entity_expansion():
    with pikepdf.Pdf.new() as pdf:
        pdf.add_blank_page()
        packet = pdf.make_stream(
            b'<!DOCTYPE data [<!ENTITY secret "' + TERM.encode() +
            b'">]><data>&secret;</data>')
        pdf.Root.AcroForm = pikepdf.Dictionary(XFA=packet)
        errors, families = [], []
        assert list(object_strings(pdf, on_error=errors.append, on_family=families.append)) == []
    assert errors == ['object_fields_unresolved']
    family = next(item for item in families if item['family'] == 'xfa_forms')
    assert family['status'] == 'failed'
    assert family['reason'] == 'family_inspection_incomplete'
