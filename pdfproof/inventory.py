"""Bounded detection of selected attachment references, without reading contents."""
import pikepdf


def page_resources(page, *, max_depth=64):
    """Resolve inherited resources without inserting dictionaries into the PDF."""
    node, seen = page.obj, set()
    for _ in range(max_depth + 1):
        if not isinstance(node,pikepdf.Dictionary):
            raise ValueError('invalid page resource parent')
        value = node.get('/Resources')
        if value is not None:
            if not isinstance(value,pikepdf.Dictionary):
                raise ValueError('invalid page resources')
            return value
        identity = node.objgen
        if identity != (0,0):
            if identity in seen:
                raise ValueError('cyclic page resource parents')
            seen.add(identity)
        node = node.get('/Parent')
        if node is None:
            return {}
    raise ValueError('page resource depth limit')


def attachment_references(pdf, *, max_nodes=10000, max_depth=64):
    """Yield reference source, page, name-tree key and file specification.

    File specification dictionaries are inspected without opening /EF streams.
    """
    nodes = 0
    visited = set()

    def tick(depth):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('attachment traversal limit')

    def filespec(obj):
        tick(0)
        if not isinstance(obj, pikepdf.Dictionary):
            raise ValueError('unsupported file specification')
        return obj

    def tree(node, depth=0):
        tick(depth)
        if not isinstance(node, pikepdf.Dictionary):
            raise ValueError('invalid embedded files name tree')
        identity = node.objgen
        if identity != (0, 0):
            if identity in visited:
                raise ValueError('cyclic embedded files name tree')
            visited.add(identity)
        names = node.get('/Names', [])
        if len(names) % 2:
            raise ValueError('invalid embedded files name tree')
        for i in range(1, len(names), 2):
            yield ('name_tree', None, names[i - 1], filespec(names[i]))
        for child in node.get('/Kids', []):
            yield from tree(child, depth + 1)

    names = pdf.Root.get('/Names')
    if names is not None and names.get('/EmbeddedFiles') is not None:
        yield from tree(names['/EmbeddedFiles'])
    for spec in pdf.Root.get('/AF', []):
        yield ('catalog_associated', None, None, filespec(spec))
    for page_number, page in enumerate(pdf.pages, 1):
        for spec in page.obj.get('/AF', []):
            yield ('page_associated', page_number, None, filespec(spec))
        for annotation in page.obj.get('/Annots', []):
            for spec in annotation.get('/AF', []):
                yield ('annotation_associated', page_number, None, filespec(spec))
            if annotation.get('/Subtype') == pikepdf.Name.FileAttachment:
                spec = annotation.get('/FS')
                if spec is not None:
                    yield ('file_annotations', page_number, None, filespec(spec))

    structures_seen = set()

    def structure(node, depth=0):
        tick(depth)
        if isinstance(node, pikepdf.Array):
            for child in node:
                yield from structure(child, depth + 1)
        elif isinstance(node, pikepdf.Dictionary):
            identity = node.objgen
            if identity != (0, 0):
                if identity in structures_seen:
                    return
                structures_seen.add(identity)
            for spec in node.get('/AF', []):
                yield ('structure_associated', None, None, filespec(spec))
            for key in ('/K', '/Kids'):
                if node.get(key) is not None:
                    yield from structure(node[key], depth + 1)

    if pdf.Root.get('/StructTreeRoot') is not None:
        yield from structure(pdf.Root.StructTreeRoot)

    def xobject(obj, page_number, source, ancestors, depth=0):
        tick(depth)
        if not isinstance(obj, pikepdf.Stream):
            raise ValueError('invalid XObject reference')
        identity = obj.objgen
        if identity in ancestors:
            return
        for spec in obj.get('/AF', []):
            yield (source, page_number, None, filespec(spec))
        resources = obj.get('/Resources', {})
        for _, child in resources.get('/XObject', {}).items():
            yield from xobject(child, page_number, source, ancestors | {identity}, depth + 1)

    for page_number, page in enumerate(pdf.pages, 1):
        for _, obj in page_resources(page, max_depth=max_depth).get('/XObject', {}).items():
            yield from xobject(obj, page_number, 'xobject_associated', set())
        for annotation in page.obj.get('/Annots', []):
            for _, value in annotation.get('/AP', {}).items():
                if isinstance(value, pikepdf.Stream):
                    yield from xobject(value, page_number, 'appearance_associated', set())
                elif isinstance(value, pikepdf.Dictionary):
                    for _, state in value.items():
                        yield from xobject(state, page_number, 'appearance_associated', set())


def attachments(pdf, *, max_nodes=10000, max_depth=64):
    counts = {'name_tree': 0, 'catalog_associated': 0, 'page_associated': 0, 'file_annotations': 0}
    expanded = False
    for source, _, _, spec in attachment_references(pdf, max_nodes=max_nodes, max_depth=max_depth):
        if source not in counts:
            counts[source] = 0
            expanded = True
        ef = spec.get('/EF')
        if isinstance(ef, pikepdf.Dictionary) and bool(ef):
            counts[source] += 1
    return {'embedded_references_by_source': counts,
            'embedded_file_contents_inspected': False,
            'attachment_inventory_scope': ('selected_associated_reference_contexts_v2' if expanded else
                                           'name_tree_catalog_page_and_file_annotations')}
