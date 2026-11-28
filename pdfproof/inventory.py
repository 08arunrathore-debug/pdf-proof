"""Bounded detection of selected attachment references, without reading contents."""
import pikepdf


def attachments(pdf, *, max_nodes=10000, max_depth=64):
    counts = {'name_tree': 0, 'catalog_associated': 0, 'page_associated': 0, 'file_annotations': 0}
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
        ef = obj.get('/EF')
        return isinstance(ef, pikepdf.Dictionary) and bool(ef)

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
            if filespec(names[i]):
                counts['name_tree'] += 1
        for child in node.get('/Kids', []):
            tree(child, depth + 1)

    names = pdf.Root.get('/Names')
    if names is not None and names.get('/EmbeddedFiles') is not None:
        tree(names['/EmbeddedFiles'])
    for spec in pdf.Root.get('/AF', []):
        if filespec(spec):
            counts['catalog_associated'] += 1
    for page in pdf.pages:
        for spec in page.obj.get('/AF', []):
            if filespec(spec):
                counts['page_associated'] += 1
        for annotation in page.obj.get('/Annots', []):
            if annotation.get('/Subtype') == pikepdf.Name.FileAttachment:
                spec = annotation.get('/FS')
                if spec is not None and filespec(spec):
                    counts['file_annotations'] += 1
    return {'embedded_references_by_source': counts,
            'embedded_file_contents_inspected': False,
            'attachment_inventory_scope': 'name_tree_catalog_page_and_file_annotations'}
