"""Narrow feasibility probe, not a general tagged-PDF or privacy scanner."""
from pathlib import Path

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


def tagged_sequence(path: Path, *, max_nodes: int = 10000, max_depth: int = 64) -> list[dict]:
    """Resolve nested structure elements with direct page MCIDs and simple text.

    Form content references, nested MCIDs, and replacement text are rejected to
    avoid silently treating an incomplete mapping as a complete sequence.
    """
    with pikepdf.open(path) as pdf:
        pages = {page.obj.objgen: i + 1 for i, page in enumerate(pdf.pages)}
        blocks = {}
        nodes = 0
        for page in pdf.pages:
            stack = []
            for operands, operator in pikepdf.parse_content_stream(page):
                nodes += 1
                if nodes > max_nodes:
                    raise ValueError('content limit')
                op = str(operator)
                if op in ('BDC', 'BMC'):
                    current = stack[-1] if stack else None
                    if op == 'BDC':
                        if len(operands) != 2:
                            raise ValueError('invalid marked content')
                        properties = operands[1]
                        if isinstance(properties, pikepdf.Name):
                            resources = page.obj.get('/Resources', {})
                            properties = resources.get('/Properties', {}).get(str(properties))
                        if not isinstance(properties, pikepdf.Dictionary):
                            raise ValueError('unresolved marked-content properties')
                        if properties.get('/ActualText') is not None:
                            raise ValueError('unsupported replacement text')
                        if '/MCID' in properties:
                            if current is not None:
                                raise ValueError('nested MCIDs are unsupported')
                            current = int(properties.MCID)
                    stack.append(current)
                    if len(stack) > max_depth:
                        raise ValueError('marked content depth limit')
                elif op == 'EMC':
                    if not stack:
                        raise ValueError('unbalanced marked content')
                    stack.pop()
                elif stack and stack[-1] is not None:
                    key = (page.obj.objgen, stack[-1])
                    if op in ('Tj', "'", '"'):
                        blocks[key] = blocks.get(key, '') + str(operands[-1])
                    elif op == 'TJ':
                        blocks[key] = blocks.get(key, '') + ''.join(str(x) for x in operands[0] if isinstance(x, pikepdf.String))
                    elif op == 'Do':
                        raise ValueError('unsupported nested content')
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
                if key not in blocks or key[0] not in pages or key in used:
                    raise ValueError('unresolved or duplicate marked content')
                used.add(key)
                result.append({'page': pages[key[0]], 'mcid': node, 'text': blocks[key]})
            elif isinstance(node, pikepdf.Dictionary):
                identity = node.objgen
                if identity != (0, 0):
                    if identity in visited:
                        raise ValueError('cyclic or repeated structure element')
                    visited.add(identity)
                if node.get('/ActualText') is not None or node.get('/Stm') is not None:
                    raise ValueError('unsupported replacement text or content stream')
                page = node.get('/Pg', inherited_page)
                if node.get('/Type') == pikepdf.Name.MCR:
                    mcid = node.get('/MCID')
                    if not isinstance(mcid, int):
                        raise ValueError('invalid marked content reference')
                    visit(mcid, page, depth + 1)
                else:
                    child = node.get('/K')
                    if child is not None:
                        visit(child, page, depth + 1)
            else:
                raise ValueError('unsupported structure element')

        visit(root)
        return result
