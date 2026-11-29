"""Bounded detection of selected attachment references, without reading contents."""
import pikepdf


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
            if annotation.get('/Subtype') == pikepdf.Name.FileAttachment:
                spec = annotation.get('/FS')
                if spec is not None:
                    yield ('file_annotations', page_number, None, filespec(spec))


def attachments(pdf, *, max_nodes=10000, max_depth=64):
    counts = {'name_tree': 0, 'catalog_associated': 0, 'page_associated': 0, 'file_annotations': 0}
    for source, _, _, spec in attachment_references(pdf, max_nodes=max_nodes, max_depth=max_depth):
        ef = spec.get('/EF')
        if isinstance(ef, pikepdf.Dictionary) and bool(ef):
            counts[source] += 1
    return {'embedded_references_by_source': counts,
            'embedded_file_contents_inspected': False,
            'attachment_inventory_scope': 'name_tree_catalog_page_and_file_annotations'}
