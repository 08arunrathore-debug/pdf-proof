"""Narrow feasibility probe, not a general tagged-PDF or privacy scanner."""
from pathlib import Path
import hashlib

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


def tagged_sequence(path: Path, *, max_nodes: int = 10000, max_depth: int = 64, max_operators: int = 100000, max_image_bytes: int = 8 * 1024 * 1024) -> list[dict]:
    """Resolve nested structure elements with direct page MCIDs and simple text.

    Form content references, nested MCIDs and ambiguous replacement text are
    rejected to avoid silently treating incomplete mappings as complete.
    """
    with pikepdf.open(path) as pdf:
        pages = {page.obj.objgen: i + 1 for i, page in enumerate(pdf.pages)}
        blocks = {}
        images = {}
        marked_keys = set()
        marked_activity = set()
        nodes = 0
        operators = 0
        for page in pdf.pages:
            stack = []
            for operands, operator in pikepdf.parse_content_stream(page):
                operators += 1
                if operators > max_operators:
                    raise ValueError('content limit')
                op = str(operator)
                if op in ('BDC', 'BMC'):
                    current, suppressed = stack[-1] if stack else (None, False)
                    if op == 'BDC':
                        if len(operands) != 2:
                            raise ValueError('invalid marked content')
                        properties = operands[1]
                        if isinstance(properties, pikepdf.Name):
                            resources = page.obj.get('/Resources', {})
                            properties = resources.get('/Properties', {}).get(str(properties))
                        if not isinstance(properties, pikepdf.Dictionary):
                            raise ValueError('unresolved marked-content properties')
                        replacement = properties.get('/ActualText')
                        if replacement is not None and (not isinstance(replacement, pikepdf.String) or current is not None or '/MCID' not in properties):
                            raise ValueError('unsupported replacement text')
                        if '/MCID' in properties:
                            if current is not None:
                                raise ValueError('nested MCIDs are unsupported')
                            current = int(properties.MCID)
                            marked_keys.add((page.obj.objgen, current))
                        if replacement is not None:
                            key = (page.obj.objgen, current)
                            if key in blocks or key in images:
                                raise ValueError('ambiguous replacement text')
                            blocks[key] = str(replacement)
                            suppressed = True
                    stack.append((current, suppressed))
                    if len(stack) > max_depth:
                        raise ValueError('marked content depth limit')
                elif op == 'EMC':
                    if not stack:
                        raise ValueError('unbalanced marked content')
                    stack.pop()
                elif stack and stack[-1][0] is not None and not stack[-1][1]:
                    key = (page.obj.objgen, stack[-1][0])
                    marked_activity.add(key)
                    if op in ('Tj', "'", '"'):
                        if key in images:
                            raise ValueError('mixed image and text content')
                        blocks[key] = blocks.get(key, '') + str(operands[-1])
                    elif op == 'TJ':
                        if key in images:
                            raise ValueError('mixed image and text content')
                        blocks[key] = blocks.get(key, '') + ''.join(str(x) for x in operands[0] if isinstance(x, pikepdf.String))
                    elif op == 'Do':
                        resources = page.obj.get('/Resources', {})
                        xobject = resources.get('/XObject', {}).get(str(operands[0])) if operands else None
                        if xobject is None or xobject.get('/Subtype') != pikepdf.Name.Image:
                            raise ValueError('unsupported nested content')
                        if key in images or key in blocks:
                            raise ValueError('ambiguous image content')
                        # Hash raw image bytes only in memory; do not emit this anchor.
                        length = xobject.get('/Length')
                        if not isinstance(length, int) or length < 0 or length > max_image_bytes:
                            raise ValueError('image anchor size limit')
                        image_bytes = xobject.read_raw_bytes()
                        if len(image_bytes) > max_image_bytes:
                            raise ValueError('image anchor size limit')
                        images[key] = hashlib.sha256(image_bytes).hexdigest()
            if stack:
                raise ValueError('unbalanced marked content')
        root = pdf.Root.get('/StructTreeRoot')
        if root is None:
            raise ValueError('missing structure tree')
        result = []
        visited = set()
        used = set()

        def visit(node, inherited_page=None, depth=0):
            nonlocal nodes
            nodes += 1
            if nodes > max_nodes or depth > max_depth:
                raise ValueError('structure traversal limit')
            if isinstance(node, pikepdf.Array):
                for child in node:
                    visit(child, inherited_page, depth + 1)
            elif isinstance(node, int):
                if inherited_page is None:
                    raise ValueError('missing page for MCID')
                key = (inherited_page.objgen, node)
                if key[0] not in pages:
                    raise ValueError('unresolved page mapping')
                if key in used:
                    raise ValueError('duplicate marked content')
                if key not in blocks and key not in images:
                    if key in marked_keys and key not in marked_activity:
                        used.add(key)
                        return
                    raise ValueError('unresolved marked content')
                used.add(key)
                result.append({'page': pages[key[0]], 'mcid': node,
                               'kind': 'image' if key in images else 'text',
                               'text': images[key] if key in images else blocks[key]})
            elif isinstance(node, pikepdf.Dictionary):
                identity = node.objgen
                if identity != (0, 0):
                    if identity in visited:
                        raise ValueError('cyclic or repeated structure element')
                    visited.add(identity)
                if node.get('/Stm') is not None:
                    raise ValueError('unsupported replacement text or content stream')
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
                    visit(mcid, page, depth + 1)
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
                                           'kind': 'text', 'text': str(replacement)}]
            else:
                raise ValueError('unsupported structure element')

        visit(root)
        return result
