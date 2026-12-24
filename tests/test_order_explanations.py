"""Actual tagged PDF sequence edits have masked, reference-based explanations."""
import hashlib
import json

import pikepdf
import pytest

from pdfproof.order import compare_order


def tagged(path, values):
    with pikepdf.Pdf.new() as pdf:
        page=pdf.add_blank_page()
        page.obj.Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
            Type=pikepdf.Name.Font,Subtype=pikepdf.Name.Type1,BaseFont=pikepdf.Name.Helvetica)))
        root=pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
        elems=[];contents=[]
        for mcid,value in enumerate(values):
            contents.append(f'/P <</MCID {mcid}>> BDC BT /F1 12 Tf 40 {700-mcid*30} Td ({value}) Tj ET EMC')
            elems.append(pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem,
                S=pikepdf.Name.P,P=root,Pg=page.obj,K=mcid)))
        page.obj.Contents=pdf.make_stream('\n'.join(contents).encode())
        page.obj.StructParents=0
        root.K=pikepdf.Array(elems)
        root.ParentTree=pdf.make_indirect(pikepdf.Dictionary(Nums=pikepdf.Array([0,pikepdf.Array(elems)])))
        pdf.Root.StructTreeRoot=root
        pdf.save(path)


@pytest.mark.parametrize('values,explanations,classification',[
    (['Alpha','Beta'],set(),'unchanged'),
    (['Alpha','Gamma','Beta'],{'inserted_content'},'content_or_order_changed'),
    (['Alpha'],{'removed_content'},'content_or_order_changed'),
    (['Alpha','Gamma'],{'replaced_content'},'content_or_order_changed'),
    (['Beta','Alpha'],{'reordered_content'},'order_changed'),
])
def test_tagged_sequence_edit_explanations(tmp_path,values,explanations,classification):
    before=tmp_path/'before.pdf';after=tmp_path/'after.pdf'
    tagged(before,['Alpha','Beta']);tagged(after,values)
    hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (before,after)]
    changes,refs,actual,_=compare_order(after,before,max_bytes=1000000,max_pages=10)
    assert actual==classification
    assert {c['explanation'] for c in changes}==explanations
    assert all(c['explanation_version']=='sequence-diff-v1' for c in changes)
    assert all(ref['page']==1 for ref in refs)
    evidence=json.dumps(changes)
    assert all(value not in evidence for value in ('Alpha','Beta','Gamma'))
    assert hashes==[hashlib.sha256(p.read_bytes()).hexdigest() for p in (before,after)]


def test_combined_move_and_edit_is_not_certified_as_pure_edit(tmp_path):
    before=tmp_path/'before.pdf';after=tmp_path/'after.pdf'
    tagged(before,['Alpha','Beta','Gamma']);tagged(after,['Beta','Alpha','Delta'])
    changes,_,classification,_=compare_order(after,before,max_bytes=1000000,max_pages=10)
    assert classification=='content_or_order_changed'
    assert 'ambiguous_content_or_order_change' in {c['explanation'] for c in changes}
