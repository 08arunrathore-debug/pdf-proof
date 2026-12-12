"""Narrow feasibility probe, not a general tagged-PDF or privacy scanner."""
from pathlib import Path
import hashlib
import json

import pikepdf
import pypdfium2 as pdfium


def locate_term(path: Path, term: str) -> list[dict]:
    """Return PDFium text bounding boxes in unrotated PDF page coordinates."""
    results = []
    pdf = pdfium.PdfDocument(path)
    try:
        for page_number in range(len(pdf)):
            page = pdf[page_number]
            text = page.get_textpage()
            try:
                search = text.search(term, match_case=True)
                try:
                    while (match := search.get_next()) is not None:
                        start, count = match
                        boxes = [text.get_charbox(i) for i in range(start, start + count)]
                        results.append({'page': page_number + 1,
                                        'bbox': [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                 max(b[2] for b in boxes), max(b[3] for b in boxes)]})
                finally:
                    search.close()
            finally:
                text.close()
                page.close()
    finally:
        pdf.close()
    return results


def tagged_sequence(path: Path, *, max_nodes: int = 10000, max_depth: int = 64, max_operators: int = 1000000, max_image_bytes: int = 8 * 1024 * 1024) -> list[dict]:
    """Resolve nested structure elements with direct page MCIDs and simple text.

    Explicit MCR references to uniquely invoked form streams are supported.
    Reused forms, nested MCIDs and ambiguous replacement text are rejected
    rather than silently treating incomplete mappings as complete.
    """
    with pikepdf.open(path) as pdf:
        pages = {page.obj.objgen: i + 1 for i, page in enumerate(pdf.pages)}
        root = pdf.Root.get('/StructTreeRoot')
        if root is None:
            raise ValueError('missing structure tree')
        blocks = {}
        images = {}
        pieces = {}
        graphics = {}
        graphic_hashes = {}
        paint_ops = {'f', 'F', 'f*', 'S', 's', 'B', 'B*', 'b', 'b*', 'sh'}

        def append_text(key, value):
            marked_activity.add(key)
            blocks[key] = blocks.get(key, '') + value
            sequence = pieces.setdefault(key, [])
            if sequence and sequence[-1][0] == 'text':
                sequence[-1][1] += value
            else:
                sequence.append(['text', value])
        marked_keys = set()
        marked_activity = set()
        nodes = 0
        operators = 0
        def parse_stream(stream, resources, page_id, stream_id, ancestors, depth=0, inherited_mcid=None):
            nonlocal operators
            if depth > max_depth:
                raise ValueError('form nesting limit')
            stack = []
            replacements = []
            for operands, operator in pikepdf.parse_content_stream(stream):
                operators += 1
                if operators > max_operators:
                    raise ValueError('content limit')
                op = str(operator)
                frame = stack[-1] if stack else (inherited_mcid, False, False)
                if op in ('BDC', 'BMC'):
                    current, suppressed, artifact = frame
                    artifact = artifact or (bool(operands) and operands[0] == pikepdf.Name.Artifact)
                    suppressed = suppressed or artifact
                    pending = None
                    if op == 'BDC':
                        if len(operands) != 2:
                            raise ValueError('invalid marked content')
                        properties = operands[1]
                        if isinstance(properties, pikepdf.Name):
                            properties = resources.get('/Properties', {}).get(str(properties))
                        if not isinstance(properties, pikepdf.Dictionary):
                            raise ValueError('unresolved marked-content properties')
                        replacement = properties.get('/ActualText')
                        if replacement is not None and not isinstance(replacement, pikepdf.String):
                            raise ValueError('unsupported replacement text')
                        if '/MCID' in properties:
                            if artifact and current is None:
                                artifact, suppressed = False, False
                            if current is not None:
                                raise ValueError('nested MCIDs are unsupported')
                            current = int(properties.MCID)
                            key = (page_id, stream_id, current)
                            if key in marked_keys:
                                raise ValueError('repeated marked content')
                            marked_keys.add(key)
                            for outer in replacements:
                                if outer is not None and outer['key'] is None:
                                    outer['keys'].add(key)
                        if replacement is not None and not artifact:
                            key = (page_id, stream_id, current)
                            if current is None and not suppressed:
                                pending = {'text': str(replacement), 'shown': False, 'key': None, 'keys': set()}
                            elif current is not None and '/MCID' not in properties and not suppressed:
                                pending = {'text': str(replacement), 'shown': False, 'key': key}
                            elif not suppressed:
                                append_text(key, str(replacement))
                            suppressed = True
                    stack.append((current, suppressed, artifact))
                    replacements.append(pending)
                    if len(stack) > max_depth:
                        raise ValueError('marked content depth limit')
                elif op == 'EMC':
                    if not stack:
                        raise ValueError('unbalanced marked content')
                    pending = replacements.pop()
                    if pending is not None and pending['key'] is None:
                        if len(pending['keys']) > 1:
                            raise ValueError('unresolved replacement text mapping')
                        pending['key'] = next(iter(pending['keys']), None)
                        if pending['key'] is None:
                            pending = None  # No referenced MCID: outside the tagged sequence.
                    if pending is not None:
                        if not pending['shown'] and not pending['text'].isspace():
                            raise ValueError('unsupported replacement text')
                        key = pending['key']
                        append_text(key, pending['text'])
                        marked_activity.add(key)
                    stack.pop()
                elif op == 'Do' and any(item is not None for item in replacements):
                    obj = resources.get('/XObject', {}).get(str(operands[0])) if len(operands) == 1 else None
                    if not isinstance(obj, pikepdf.Stream) or obj.get('/Subtype') not in (pikepdf.Name.Image, pikepdf.Name.Form):
                        raise ValueError('unsupported replacement text')
                    for item in replacements:
                        if item is not None:
                            item['shown'] = True
                elif (op in ('Tj', 'TJ', "'", '"') or op in paint_ops) and any(item is not None for item in replacements):
                    for item in replacements:
                        if item is not None:
                            item['shown'] = True
                elif op == 'Do' and not frame[1]:
                    xobject = resources.get('/XObject', {}).get(str(operands[0])) if operands else None
                    if xobject is None:
                        raise ValueError('unresolved nested content')
                    subtype = xobject.get('/Subtype')
                    current = frame[0]
                    if subtype == pikepdf.Name.Form:
                        identity = xobject.objgen
                        if identity == (0, 0) or identity in ancestors:
                            raise ValueError('cyclic or direct form content')
                        parse_stream(xobject, xobject.get('/Resources', resources), page_id,
                                     stream_id if current is not None else identity, ancestors | {identity},
                                     depth + 1, inherited_mcid=current)
                    elif current is not None and subtype == pikepdf.Name.Image:
                        key = (page_id, stream_id, current)
                        marked_activity.add(key)
                        length = xobject.get('/Length')
                        if not isinstance(length, int) or length < 0 or length > max_image_bytes:
                            raise ValueError('image anchor size limit')
                        image_bytes = xobject.read_raw_bytes()
                        if len(image_bytes) > max_image_bytes:
                            raise ValueError('image anchor size limit')
                        digest = hashlib.sha256(image_bytes).hexdigest()
                        images[key] = digest
                        pieces.setdefault(key, []).append(['image', digest])
                    elif current is not None:
                        raise ValueError('unsupported nested content')
                elif frame[0] is not None and not frame[1]:
                    key = (page_id, stream_id, frame[0])
                    if op in ('Tj', "'", '"'):
                        append_text(key, str(operands[-1]))
                    elif op == 'TJ':
                        append_text(key, ''.join(str(x) for x in operands[0] if isinstance(x, pikepdf.String)))
                    elif op == 'INLINE IMAGE':
                        raise ValueError('unsupported nested content operator')
                    else:
                        fingerprint = graphic_hashes.setdefault(key, hashlib.sha256())
                        fingerprint.update(json.dumps([op, [str(x) for x in operands]]).encode('utf-8'))
                        if op in paint_ops:
                            marked_activity.add(key)
                            digest = fingerprint.hexdigest()
                            graphics[key] = digest
                            sequence = pieces.setdefault(key, [])
                            if sequence and sequence[-1][0] == 'graphic':
                                sequence[-1][1] = digest
                            else:
                                sequence.append(['graphic', digest])

            if stack:
                raise ValueError('unbalanced marked content')

        for page in pdf.pages:
            parse_stream(page, page.obj.get('/Resources', {}), page.obj.objgen, None, set())
        result = []
        visited = set()
        used = set()

        def visit(node, inherited_page=None, depth=0, stream_id=None):
            nonlocal nodes
            nodes += 1
            if nodes > max_nodes or depth > max_depth:
                raise ValueError('structure traversal limit')
            if isinstance(node, pikepdf.Array):
                for child in node:
                    visit(child, inherited_page, depth + 1, stream_id)
            elif isinstance(node, int):
                if inherited_page is None:
                    raise ValueError('missing page for MCID')
                key = (inherited_page.objgen, stream_id, node)
                if key[0] not in pages:
                    raise ValueError('unresolved page mapping')
                if key in used:
                    raise ValueError('duplicate marked content')
                if key not in blocks and key not in images and key not in graphics:
                    if key in marked_keys and key not in marked_activity:
                        used.add(key)
                        return
                    raise ValueError('unresolved marked content')
                used.add(key)
                composite = len(pieces[key]) > 1
                result.append({'page': pages[key[0]], 'mcid': node,
                               'kind': 'mixed' if composite else pieces[key][0][0],
                               'text': json.dumps(pieces[key], ensure_ascii=False) if composite else pieces[key][0][1],
                               'stream': list(stream_id) if stream_id is not None else None})
            elif isinstance(node, pikepdf.Dictionary):
                identity = node.objgen
                if identity != (0, 0):
                    if identity in visited:
                        raise ValueError('cyclic or repeated structure element')
                    visited.add(identity)
                if node.get('/Type') == pikepdf.Name.OBJR:
                    target = node.get('/Obj')
                    if not isinstance(target, pikepdf.Dictionary) or target.get('/Subtype') not in (pikepdf.Name.Widget, pikepdf.Name.Link):
                        raise ValueError('unsupported object reference')
                    link = target.get('/Subtype') == pikepdf.Name.Link
                    action = target.get('/A') if link else None
                    link_value = None
                    if link:
                        if isinstance(action, pikepdf.Dictionary) and '/Next' not in action and '/Dest' not in target:
                            if action.get('/S') == pikepdf.Name.URI and isinstance(action.get('/URI'), pikepdf.String):
                                link_value = {'uri': str(action.URI)}
                            elif action.get('/S') == pikepdf.Name.GoTo and isinstance(action.get('/D'), (pikepdf.String, pikepdf.Name)):
                                link_value = {'named_destination': str(action.D)}
                        elif action is None and isinstance(target.get('/Dest'), (pikepdf.String, pikepdf.Name)):
                            link_value = {'named_destination': str(target.Dest)}
                        if link_value is None:
                            raise ValueError('unsupported object reference')
                    page_matches = [p for p in pdf.pages if any(
                        isinstance(a, pikepdf.Dictionary) and a.objgen != (0, 0) and a.objgen == target.objgen
                        for a in p.obj.get('/Annots', []))]
                    page = node.get('/Pg', inherited_page)
                    if len(page_matches) != 1 or (page is not None and page.objgen != page_matches[0].obj.objgen):
                        raise ValueError('unresolved annotation page mapping' if link else 'unresolved widget page mapping')
                    page = page_matches[0].obj
                    reference = ('link' if link else 'widget', target.objgen)
                    if target.objgen == (0, 0) or reference in used:
                        raise ValueError('repeated or direct widget reference')
                    used.add(reference)
                    if link:
                        contents = target.get('/Contents')
                        if contents is not None and not isinstance(contents, pikepdf.String):
                            raise ValueError('unsupported object reference')
                        link_value['contents'] = str(contents or '')
                        result.append({'page': pages[page.objgen], 'mcid': None, 'kind': 'link',
                                       'annotation': list(target.objgen), 'stream': None,
                                       'text': json.dumps(link_value, sort_keys=True)})
                        return
                    fields = {}
                    field = target
                    parents = set()
                    for _ in range(max_depth):
                        if not isinstance(field, pikepdf.Dictionary) or field.objgen in parents:
                            raise ValueError('unresolved widget field mapping')
                        parents.add(field.objgen)
                        for key in ('/FT', '/T', '/TU', '/V'):
                            value = field.get(key)
                            if value is not None and not isinstance(value, (pikepdf.String, pikepdf.Name)):
                                raise ValueError('unresolved widget field mapping')
                            if key not in fields and isinstance(value, (pikepdf.String, pikepdf.Name)):
                                fields[key] = str(value)
                        field = field.get('/Parent')
                        if field is None:
                            break
                    else:
                        raise ValueError('unresolved widget field mapping')
                    if '/FT' not in fields or not any(key in fields for key in ('/T', '/TU')):
                        raise ValueError('unresolved widget field mapping')
                    result.append({'page': pages[page.objgen], 'mcid': None, 'kind': 'widget',
                                   'widget': list(target.objgen), 'stream': None,
                                   'text': json.dumps(fields, sort_keys=True, ensure_ascii=False)})
                    return
                stream = node.get('/Stm')
                if stream is not None and (node.get('/Type') != pikepdf.Name.MCR or not isinstance(stream, pikepdf.Stream) or stream.objgen == (0, 0)):
                    raise ValueError('unsupported content stream reference')
                replacement = node.get('/ActualText')
                if replacement is not None and not isinstance(replacement, pikepdf.String):
                    raise ValueError('unsupported replacement text')
                page = node.get('/Pg', inherited_page)
                if node.get('/Type') == pikepdf.Name.MCR:
                    if replacement is not None:
                        raise ValueError('unsupported replacement text')
                    mcid = node.get('/MCID')
                    if not isinstance(mcid, int):
                        raise ValueError('invalid marked content reference')
                    visit(mcid, page, depth + 1, stream.objgen if stream is not None else None)
                else:
                    child = node.get('/K')
                    start = len(result)
                    if child is not None:
                        visit(child, page, depth + 1)
                    if replacement is not None:
                        mapped = result[start:]
                        if not mapped or len({item['page'] for item in mapped}) != 1:
                            raise ValueError('unresolved replacement text mapping')
                        result[start:] = [{'page': mapped[0]['page'], 'mcid': mapped[0]['mcid'],
                                           'kind': 'text', 'text': str(replacement), 'stream': mapped[0]['stream']}]
            else:
                raise ValueError('unsupported structure element')

        visit(root)
        return result
