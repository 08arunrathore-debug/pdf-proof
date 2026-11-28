"""Inspect selected reachable PDF string fields with traversal limits."""
import pikepdf


def object_strings(pdf, *, max_nodes=10000, max_depth=64):
    """Yield (source, page, text) for selected fields; fail closed on limits."""
    visited = set()
    nodes = 0

    def walk(obj, source, keys, depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('object traversal limit')
        if isinstance(obj, pikepdf.Array):
            for value in obj:
                yield from walk(value, source, keys, depth + 1)
        elif isinstance(obj, pikepdf.Dictionary):
            identity = obj.objgen
            if identity != (0, 0):
                if identity in visited:
                    return
                visited.add(identity)
            for key in keys:
                value = obj.get(key)
                if isinstance(value, pikepdf.String):
                    yield (source, None, str(value))
            for key in ('/K', '/Kids'):
                child = obj.get(key)
                if child is not None:
                    yield from walk(child, source, keys, depth + 1)

    for _, value in pdf.docinfo.items():
        if isinstance(value, pikepdf.String):
            yield ('document_info', None, str(value))
    for page_number, page in enumerate(pdf.pages, 1):
        for annotation in page.obj.get('/Annots', []):
            value = annotation.get('/Contents')
            if isinstance(value, pikepdf.String):
                yield ('annotation_contents', page_number, str(value))
    for page_number, page in enumerate(pdf.pages, 1):
        resources = page.obj.get('/Resources', {})
        properties = resources.get('/Properties', {})
        for operands, operator in pikepdf.parse_content_stream(page):
            if str(operator) != 'BDC' or len(operands) != 2:
                continue
            prop = operands[1]
            if isinstance(prop, pikepdf.Name):
                prop = properties.get(str(prop))
                if prop is None:
                    raise ValueError('unresolved marked-content properties')
            if isinstance(prop, pikepdf.Dictionary):
                value = prop.get('/ActualText')
                if isinstance(value, pikepdf.String):
                    yield ('marked_content_actual_text', page_number, str(value))
    form = pdf.Root.get('/AcroForm')
    if form is not None:
        yield from walk(form.get('/Fields', []), 'form_value', ('/V', '/DV'))
    visited.clear()
    structure = pdf.Root.get('/StructTreeRoot')
    if structure is not None:
        yield from walk(structure, 'structure_actual_text', ('/ActualText',))
