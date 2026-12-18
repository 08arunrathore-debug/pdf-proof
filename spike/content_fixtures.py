"""Authored paired annotation/XMP/layer fixtures with explicit ground truth."""
import argparse
import hashlib
import json
from pathlib import Path
import pikepdf

TERM = 'SYNTHETIC-AP-7924'


def font():
    return pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                             BaseFont=pikepdf.Name.Helvetica)


def appearance(pdf, text, *, split=False, nested=False, image=False, actual=False):
    value = ('[(' + text[:8] + ') 0 (' + text[8:] + ')] TJ' if split else '(' + text + ') Tj')
    content = ('BT /F1 12 Tf 10 50 Td ' + value + ' ET').encode()
    if actual:
        content = b'/Span << /ActualText (' + text.encode() + b') >> BDC ' + content + b' EMC'
    stream = pdf.make_stream(content)
    stream.Type = pikepdf.Name.XObject
    stream.Subtype = pikepdf.Name.Form
    stream.BBox = pikepdf.Array([0, 0, 250, 100])
    stream.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font()))
    if image:
        bitmap = pdf.make_stream(b'\x00')
        bitmap.Type = pikepdf.Name.XObject
        bitmap.Subtype = pikepdf.Name.Image
        bitmap.Width = bitmap.Height = 1
        bitmap.ColorSpace = pikepdf.Name.DeviceGray
        bitmap.BitsPerComponent = 8
        stream.Resources.XObject = pikepdf.Dictionary(Im=bitmap)
        stream.write(content + b' q 10 0 0 10 0 0 cm /Im Do Q')
    if nested:
        outer = pdf.make_stream(b'q 0 1 -1 0 100 0 cm /Inner Do Q')
        outer.Subtype = pikepdf.Name.Form
        outer.BBox = pikepdf.Array([0, 0, 250, 250])
        outer.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Inner=stream))
        stream = outer
    return stream


def make_pdf(path, text, *, kind='normal'):
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(400, 300))
        page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font()))
        page.obj.Contents = pdf.make_stream(b'BT /F1 12 Tf 20 250 Td (Public page text) Tj ET')
        if kind == 'xmp':
            pdf.Root.Metadata = pdf.make_stream(('<x>' + text[:8] + '<b>' + text[8:] + '</b></x>').encode())
        elif kind == 'optional':
            group = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG, Name=pikepdf.String(text)))
            pdf.Root.OCProperties = pikepdf.Dictionary(OCGs=pikepdf.Array([group]),
                D=pikepdf.Dictionary(BaseState=pikepdf.Name.OFF, OFF=pikepdf.Array([group])))
        else:
            stream = appearance(pdf, text, split=kind=='split', nested=kind=='nested',
                                image=kind=='mixed-image', actual=kind=='actual')
            if kind == 'invisible':
                stream.write(b'3 Tr ' + stream.read_bytes())
            elif kind == 'clipped':
                stream.write(b'0 0 1 1 re W n ' + stream.read_bytes())
            elif kind == 'offpage':
                stream.write(stream.read_bytes().replace(b'10 50 Td', b'9000 9000 Td'))
            ap = pikepdf.Dictionary(N=stream)
            if kind == 'states':
                ap = pikepdf.Dictionary(N=pikepdf.Dictionary(Off=appearance(pdf, 'Public state'),
                                         SensitiveStoredState=stream), R=stream, D=stream)
            widget = pdf.make_indirect(pikepdf.Dictionary(
                Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget if kind=='states' else pikepdf.Name.Stamp,
                Rect=pikepdf.Array([10, 20, 260, 120]), AP=ap))
            page.obj.Annots = pikepdf.Array([widget])
            if kind == 'states':
                widget.FT = pikepdf.Name.Btn
                widget.T = pikepdf.String('public-field')
                widget.AS = pikepdf.Name.Off
                pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array([widget]))
        pdf.save(path, fix_metadata_version=False)


CASES = {
    'normal': ('annotation_appearance_text', 1),
    'invisible': ('annotation_appearance_text', 1),
    'clipped': ('annotation_appearance_text', 1),
    'offpage': ('annotation_appearance_text', 1),
    'split': ('annotation_appearance_text', 1),
    'nested': ('annotation_appearance_text', 1),
    'states': ('annotation_appearance_text', 1),
    'actual': ('annotation_appearance_actual_text', 1),
    'mixed-image': ('annotation_appearance_text', 2),
    'xmp': ('xmp_mixed_text', 1),
    'optional': ('optional_content_name', 2),
}


def generate(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    rows = []
    for kind, (source, defective_exit) in CASES.items():
        for leaking in (False, True):
            name = kind + ('-leaking.pdf' if leaking else '-clean.pdf')
            output = destination / name
            make_pdf(output, TERM if leaking else 'Public document token', kind=kind)
            rows.append({'file': name, 'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
                         'representation': kind, 'source': source,
                         'expected_match': leaking,
                         'standard_privacy_exit': defective_exit if leaking else 2 if defective_exit==2 else 0})
    (destination / 'manifest.json').write_text(json.dumps({
        'version': 1, 'provenance': 'Authored synthetic ground truth; not customer or holdout data',
        'synthetic_term': TERM, 'cases': rows}, indent=2) + '\n', encoding='utf-8')
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('fixtures/content-cases'))
    generate(parser.parse_args().out)
