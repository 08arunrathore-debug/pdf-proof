"""Inspect selected reachable PDF string fields with traversal limits."""
import pikepdf
import xml.etree.ElementTree as ET
from time import perf_counter
from .inventory import attachment_references, page_resources
from .appearances import native_appearance

FIELD_FAMILY_NAMES = frozenset(('document_info', 'attachment_fields', 'annotations',
    'link_uris', 'bookmarks', 'xmp', 'page_marked_content', 'form_values',
    'form_metadata', 'structure_replacement_text', 'structure_alt_text',
    'annotation_appearances', 'optional_content', 'javascript_actions',
    'external_actions', 'xfa_forms'))


def safe_xml(data):
    """Parse bounded XML, rejecting declarations after decoding its encoding.

    BOM-marked UTF-16/32 metadata is supported. Unmarked NUL-containing data,
    DTDs and entities fail closed, including encoded declarations.
    """
    if len(data) > 8 * 1024 * 1024:
        raise ValueError('unsupported XML stream')
    encoding = ('utf-32' if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff'))
                else 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
    try:
        text = data.decode(encoding)
    except UnicodeError:
        raise ValueError('unsupported XML stream') from None
    if '\x00' in text or '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise ValueError('unsupported XML stream')
    root = ET.fromstring(text)
    pending = [(root, 0)]
    seen = 0
    while pending:
        element, depth = pending.pop()
        seen += 1
        if depth > 64 or seen > 10000:
            raise ValueError('unsupported XML stream')
        pending.extend((child, depth + 1) for child in element)
    return root


def object_strings(pdf, *, max_nodes=10000, max_depth=64, on_error=None,
                   on_reference=None, on_family=None, on_representation=None,
                   max_appearances=64, on_value_reference=None):
    """Yield selected strings, optionally reporting safe source-family errors.

    Without a callback, errors propagate to preserve fail-fast callers. A callback
    receives only a stable reason code; document-derived exception text is never
    reported. The traversal budget remains shared across all source families.
    """
    visited = set()
    nodes = 0
    errors = 0
    limitations = 0
    appearance_count = 0
    pending_value_reference = None

    def located_value(obj, source, page, text):
        nonlocal pending_value_reference
        number, generation = getattr(obj, 'objgen', (0, 0))
        pending_value_reference = ({'source': source, 'page': page,
            'object_number': number, 'generation': generation,
            'role': 'inspected_container'} if number > 0 else None)
        yield (source, page, text)

    def tick(depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('object traversal limit')

    def representation(obj, source, page, status, reason, *, content=False, metadata=False):
        nonlocal limitations
        if status in ('partial', 'unsupported'):
            limitations += 1
        if on_representation is not None:
            number, generation = getattr(obj, 'objgen', (0, 0))
            on_representation({'source': source, 'page': page, 'status': status,
                'reason': reason, 'object_present': True,
                'metadata_inspected': metadata, 'content_inspected': content,
                'object_number': number if number > 0 else None,
                'generation': generation if number > 0 else None})

    def reference(obj, source, page=None):
        if on_reference is None:
            return
        if isinstance(obj, pikepdf.Page):
            obj = obj.obj
        number, generation = getattr(obj, 'objgen', (0, 0))
        if number > 0:
            on_reference({'source': source, 'page': page,
                          'object_number': number, 'generation': generation,
                          'role': 'inspected_container'})

    class BudgetExhausted(Exception):
        pass

    def isolated(items):
        nonlocal errors
        try:
            yield from items
        except BudgetExhausted:
            raise
        except Exception as exc:
            errors += 1
            if on_error is None:
                raise
            if nodes > max_nodes:
                raise BudgetExhausted from None
            # Never serialize arbitrary parser exceptions or document data.
            limit_errors = {message: 'object_traversal_limit' for message in (
                'content traversal limit', 'object traversal limit', 'field traversal limit',
                'attachment traversal limit', 'outline traversal limit', 'nested form depth limit')}
            limit_errors.update({'appearance traversal limit': 'appearance_traversal_limit',
                'appearance count limit': 'appearance_count_limit',
                'appearance serialization limit': 'appearance_serialization_limit',
                'appearance text limit': 'appearance_text_limit'})
            reason = (limit_errors.get(str(exc), 'object_fields_unresolved')
                      if isinstance(exc, ValueError) else 'object_fields_unresolved')
            on_error(reason)

    def value_strings(value, source, page, depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('field traversal limit')
        if isinstance(value, pikepdf.String):
            yield (source, page, str(value))
        elif isinstance(value, pikepdf.Name):
            yield (source, page, str(value)[1:])
        elif isinstance(value, pikepdf.Array):
            for item in value:
                yield from value_strings(item, source, page, depth + 1)

    def walk(obj, source, keys, depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('object traversal limit')
        if isinstance(obj, pikepdf.Array):
            for value in obj:
                yield from walk(value, source, keys, depth + 1)
        elif isinstance(obj, pikepdf.Dictionary):
            reference(obj, source)
            identity = obj.objgen
            if identity != (0, 0):
                if identity in visited:
                    return
                visited.add(identity)
            for key in keys:
                value = obj.get(key)
                if value is not None:
                    yield from value_strings(value, source, None, depth + 1)
            for key in ('/K', '/Kids'):
                child = obj.get(key)
                if child is not None:
                    yield from walk(child, source, keys, depth + 1)

    def document_info():
        info = pdf.trailer.get('/Info')
        if info is None:
            return
        reference(info, 'document_info')
        for _, value in info.items():
            if isinstance(value, pikepdf.String):
                yield ('document_info', None, str(value))

    def attachment_fields():
        for _, page_number, key, spec in attachment_references(pdf, max_nodes=max_nodes, max_depth=max_depth):
            reference(spec, 'attachment_fields', page_number)
            if key is not None:
                yield from value_strings(key, 'attachment_name_tree_key', page_number)
            for field in ('/F', '/UF', '/DOS', '/Mac', '/Unix'):
                value = spec.get(field)
                if value is not None:
                    yield from value_strings(value, 'attachment_filename', page_number)
            description = spec.get('/Desc')
            if description is not None:
                yield from value_strings(description, 'attachment_description', page_number)

    def rich_text(value, page_number):
        nonlocal nodes
        if isinstance(value, pikepdf.Stream):
            data = value.read_bytes()
        elif isinstance(value, pikepdf.String):
            text = str(value)
            if not text.lstrip().startswith('<'):
                yield ('annotation_rich_text', page_number, text)
                return
            data = text.encode('utf-8')
        else:
            raise ValueError('unsupported rich-text representation')
        root = safe_xml(data)
        for element in root.iter():
            nodes += 1
            if nodes > max_nodes:
                raise ValueError('object traversal limit')
            for attribute in element.attrib.values():
                yield ('annotation_rich_text', page_number, attribute)
        yield ('annotation_rich_text', page_number, ''.join(root.itertext()))

    def annotation_field(annotation, key, source, page_number):
        value = annotation.get(key)
        if value is not None:
            reference(annotation, source, page_number)
            if key == '/RC':
                yield from rich_text(value, page_number)
            else:
                yield from value_strings(value, source, page_number)

    def page_annotations(page, page_number):
        for annotation in page.obj.get('/Annots', []):
            for key, source in (('/Contents', 'annotation_contents'), ('/T', 'annotation_author'),
                                ('/Subj', 'annotation_subject'), ('/NM', 'annotation_name'), ('/RC', 'annotation_rich_text')):
                yield from isolated(annotation_field(annotation, key, source, page_number))

    def annotations():
        for page_number, page in enumerate(pdf.pages, 1):
            yield from isolated(page_annotations(page, page_number))

    def link_uri(annotation, page_number):
        reference(annotation, 'link_destinations', page_number)
        action = annotation.get('/A')
        if isinstance(action, pikepdf.Dictionary) and action.get('/S') == pikepdf.Name.URI:
            uri = action.get('/URI')
            if isinstance(uri, pikepdf.String):
                yield ('link_uri', page_number, str(uri))
        if isinstance(action, pikepdf.Dictionary) and action.get('/S') == pikepdf.Name.GoTo:
            yield from value_strings(action.get('/D'), 'link_destination', page_number)
        if annotation.get('/Dest') is not None:
            yield from value_strings(annotation.get('/Dest'), 'link_destination', page_number)


    def page_link_uris(page, page_number):
        for annotation in page.obj.get('/Annots', []):
            yield from isolated(link_uri(annotation, page_number))

    def link_uris():
        # URI strings can carry identifiers even when the visible link text does not.
        for page_number, page in enumerate(pdf.pages, 1):
            yield from isolated(page_link_uris(page, page_number))

    def outline(node, depth=0):
        nonlocal nodes
        if depth > max_depth:
            raise ValueError('outline traversal limit')
        while node is not None:
            reference(node, 'bookmarks')
            if not isinstance(node, pikepdf.Dictionary):
                raise ValueError('unsupported outline')
            nodes += 1
            if nodes > max_nodes:
                raise ValueError('outline traversal limit')
            identity = node.objgen
            if identity != (0, 0):
                if identity in visited:
                    raise ValueError('cyclic outline')
                visited.add(identity)
            title = node.get('/Title')
            if isinstance(title, pikepdf.String):
                yield ('bookmark_title', None, str(title))
            action = node.get('/A')
            if isinstance(action, pikepdf.Dictionary) and action.get('/S') == pikepdf.Name.URI:
                uri = action.get('/URI')
                if isinstance(uri, pikepdf.String):
                    yield ('bookmark_uri', None, str(uri))
            if isinstance(action, pikepdf.Dictionary) and action.get('/S') == pikepdf.Name.GoTo:
                yield from value_strings(action.get('/D'), 'bookmark_destination', None)
            if node.get('/Dest') is not None:
                yield from value_strings(node.get('/Dest'), 'bookmark_destination', None)
            child = node.get('/First')
            if child is not None:
                yield from outline(child, depth + 1)
            node = node.get('/Next')

    def bookmarks():
        outlines = pdf.Root.get('/Outlines')
        if outlines is not None and outlines.get('/First') is not None:
            visited.clear()
            yield from outline(outlines['/First'])
        visited.clear()

    def metadata_values(metadata, page_number=None):
        nonlocal nodes
        if metadata is not None:
            reference(metadata, 'xmp_metadata', page_number)
            data = metadata.read_bytes()
            root = safe_xml(data)
            for element in root.iter():
                nodes += 1
                if nodes > max_nodes:
                    raise ValueError('object traversal limit')
                for value in (element.text, element.tail, *element.attrib.values()):
                    if value:
                        yield ('xmp_metadata', page_number, value)
                # XML mixed content is one logical value even when formatting
                # elements split its text. Do not join unrelated RDF siblings
                # merely because their indentation is whitespace.
                if len(element) and ((element.text or '').strip() or
                                     any((child.tail or '').strip() for child in element)):
                    yield ('xmp_mixed_text', page_number, ''.join(element.itertext()))

    def xmp():
        yield from isolated(metadata_values(pdf.Root.get('/Metadata')))
        for page_number, page in enumerate(pdf.pages, 1):
            yield from isolated(metadata_values(page.obj.get('/Metadata'), page_number))

    def marked_content(stream, resources, page_number, ancestors, depth=0):
        nonlocal nodes
        reference(stream, 'marked_content', page_number)
        if depth > max_depth:
            raise ValueError('nested form depth limit')
        properties = resources.get('/Properties', {})
        xobjects = resources.get('/XObject', {})
        for operands, operator in pikepdf.parse_content_stream(stream):
            nodes += 1
            if nodes > max_nodes:
                raise ValueError('content traversal limit')
            op = str(operator)
            if op == 'BDC' and len(operands) == 2:
                prop = operands[1]
                if isinstance(prop, pikepdf.Name):
                    prop = properties.get(str(prop))
                    if prop is None:
                        raise ValueError('unresolved marked-content properties')
                if isinstance(prop, pikepdf.Dictionary):
                    if str(operands[0]) == '/OC':
                        representation(prop, 'optional_content', page_number, 'unsupported',
                                       'optional_layer_content_not_independently_inspected', metadata=True)
                        yield from value_strings(prop.get('/Name'), 'optional_content_name', page_number)
                    for key, source in (('/ActualText', 'marked_content_actual_text'), ('/Alt', 'marked_content_alt')):
                        value = prop.get(key)
                        if isinstance(value, pikepdf.String):
                            yield (source, page_number, str(value))
            elif op == 'Do' and len(operands) == 1:
                obj = xobjects.get(str(operands[0]))
                if obj is None:
                    raise ValueError('unresolved form reference')
                if obj.get('/Subtype') == pikepdf.Name.Form:
                    identity = obj.objgen
                    if identity in ancestors:
                        raise ValueError('cyclic form reference')
                    yield from isolated(metadata_values(obj.get('/Metadata'), page_number))
                    yield from marked_content(obj, obj.get('/Resources', resources), page_number,
                                              ancestors | {identity}, depth + 1)

    def page_marked_content():
        for page_number, page in enumerate(pdf.pages, 1):
            def page_content():
                yield from marked_content(page, page_resources(page, max_depth=max_depth), page_number, set())

            yield from isolated(page_content())

    def appearance(stream, page_number):
        nonlocal appearance_count
        tick()
        appearance_count += 1
        if appearance_count > max_appearances:
            raise ValueError('appearance count limit')
        reference(stream, 'annotation_appearance', page_number)
        if not isinstance(stream, pikepdf.Stream):
            raise ValueError('unsupported appearance representation')
        try:
            # Replacement strings remain independently inspectable even when
            # native text decoding fails. Never label them visible glyphs.
            for source, page, text in isolated(marked_content(stream, stream.get('/Resources', {}),
                                                    page_number, {stream.objgen})):
                renamed = {'marked_content_actual_text': 'annotation_appearance_actual_text',
                           'marked_content_alt': 'annotation_appearance_alt',
                           'xmp_metadata': 'annotation_appearance_xmp',
                           'xmp_mixed_text': 'annotation_appearance_xmp_mixed_text'}.get(source, source)
                yield from located_value(stream, renamed, page, text)
            before_metadata = errors
            for source, page, value in isolated(metadata_values(stream.get('/Metadata'), page_number)):
                yield from located_value(stream, 'annotation_appearance_' + source, page, value)
            text, issues = native_appearance(stream)
            if text:
                yield from located_value(stream, 'annotation_appearance_text', page_number, text)
            representation(stream, 'annotation_appearance', page_number,
                           'partial' if issues else 'completed',
                           issues[0] if issues else 'native_appearance_text_inspected', content=True,
                           metadata=stream.get('/Metadata') is not None and errors == before_metadata)
        except Exception:
            representation(stream, 'annotation_appearance', page_number,
                           'failed', 'appearance_inspection_failed')
            raise

    def annotation_appearances():
        for page_number, page in enumerate(pdf.pages, 1):
            for annotation in page.obj.get('/Annots', []):
                tick()
                ap = annotation.get('/AP')
                if ap is None:
                    continue
                if not isinstance(ap, pikepdf.Dictionary):
                    raise ValueError('unsupported appearance dictionary')
                for kind in ('/N', '/R', '/D'):
                    value = ap.get(kind)
                    if value is None:
                        continue
                    if isinstance(value, pikepdf.Stream):
                        yield from isolated(appearance(value, page_number))
                    elif isinstance(value, pikepdf.Dictionary):
                        for _, state in value.items():
                            # Inspect every stored state, not just /AS. State
                            # names may contain secrets and are never exported.
                            yield from isolated(appearance(state, page_number))
                    else:
                        raise ValueError('unsupported appearance representation')

    def javascript_source(action, value, page_number):
        """Inspect static JS source without evaluating it; keep dynamic code partial."""
        if isinstance(value, pikepdf.String):
            source = str(value)
        elif isinstance(value, pikepdf.Stream):
            data = value.read_bytes()
            if len(data) > 8 * 1024 * 1024:
                representation(action, 'javascript_action', page_number, 'partial',
                               'javascript_source_size_limit', metadata=True)
                return
            try:
                if data.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
                    source = data.decode('utf-32')
                elif data.startswith((b'\xff\xfe', b'\xfe\xff')):
                    source = data.decode('utf-16')
                else:
                    source = data.decode('utf-8-sig')
            except UnicodeError:
                source = data.decode('latin-1')
        else:
            representation(action, 'javascript_action', page_number, 'unsupported',
                           'unsupported_javascript_source', metadata=True)
            return
        # Static strings can be checked, but runtime-built values and execution
        # effects are intentionally outside this read-only inspection.
        representation(action, 'javascript_action', page_number, 'partial',
                       'javascript_source_not_executed', content=True, metadata=True)
        yield from located_value(action, 'javascript_action', page_number, source)

    action_visited = set()
    outline_visited = set()

    def inspect_action(action, page_number=None, depth=0):
        tick(depth)
        if isinstance(action, pikepdf.Array):
            for child in action:
                yield from inspect_action(child, page_number, depth + 1)
        elif isinstance(action, pikepdf.Dictionary):
            identity = action.objgen
            if identity != (0, 0):
                if identity in action_visited:
                    return
                action_visited.add(identity)
            reference(action, 'javascript_action', page_number)
            if action.get('/S') == pikepdf.Name.JavaScript:
                script = action.get('/JS')
                if script is not None:
                    yield from isolated(javascript_source(action, script, page_number))
            next_action = action.get('/Next')
            if next_action is not None:
                yield from inspect_action(next_action, page_number, depth + 1)

    def additional_actions(container, page_number=None):
        mapping = container.get('/AA')
        if mapping is None:
            return
        if not isinstance(mapping, pikepdf.Dictionary):
            raise ValueError('unsupported additional actions')
        reference(mapping, 'javascript_action', page_number)
        for event, action in mapping.items():
            yield from located_value(mapping, 'javascript_action_event', page_number,
                                     str(pikepdf.Name(event))[1:])
            yield from inspect_action(action, page_number)

    javascript_name_tree_seen = set()

    def javascript_name_tree(node, depth=0):
        tick(depth)
        if not isinstance(node, pikepdf.Dictionary):
            raise ValueError('invalid javascript name tree')
        identity = node.objgen
        if identity != (0, 0):
            if identity in javascript_name_tree_seen:
                raise ValueError('cyclic javascript name tree')
            javascript_name_tree_seen.add(identity)
        reference(node, 'javascript_name_tree')
        names = node.get('/Names', pikepdf.Array())
        if not isinstance(names, pikepdf.Array) or len(names) % 2:
            raise ValueError('invalid javascript name tree')
        for index in range(0, len(names), 2):
            for key in value_strings(names[index], 'javascript_name_tree_key', None):
                yield from located_value(node, key[0], key[1], key[2])
            yield from inspect_action(names[index + 1], None)
        for child in node.get('/Kids', []):
            yield from javascript_name_tree(child, depth + 1)

    def field_actions(node, depth=0):
        tick(depth)
        if isinstance(node, pikepdf.Array):
            for child in node:
                yield from isolated(field_actions(child, depth + 1))
        elif isinstance(node, pikepdf.Dictionary):
            yield from isolated(additional_actions(node))
            for child in node.get('/Kids', []):
                yield from isolated(field_actions(child, depth + 1))

    def outline_actions(node, depth=0):
        while node is not None:
            tick(depth)
            identity = node.objgen if isinstance(node, pikepdf.Dictionary) else (0, 0)
            if identity != (0, 0):
                if identity in outline_visited:
                    raise ValueError('cyclic outline actions')
                outline_visited.add(identity)
            if not isinstance(node, pikepdf.Dictionary):
                raise ValueError('unsupported outline actions')
            yield from isolated(inspect_action(node.get('/A')))
            yield from isolated(additional_actions(node))
            child = node.get('/First')
            if child is not None:
                yield from isolated(outline_actions(child, depth + 1))
            node = node.get('/Next')

    def javascript_actions():
        root = pdf.Root
        yield from isolated(inspect_action(root.get('/OpenAction')))
        yield from isolated(additional_actions(root))
        names = root.get('/Names')
        if isinstance(names, pikepdf.Dictionary) and names.get('/JavaScript') is not None:
            yield from isolated(javascript_name_tree(names['/JavaScript']))
        for page_number, page in enumerate(pdf.pages, 1):
            yield from isolated(additional_actions(page.obj, page_number))
            for annotation in page.obj.get('/Annots', []):
                yield from isolated(inspect_action(annotation.get('/A'), page_number))
                yield from isolated(additional_actions(annotation, page_number))
        form = root.get('/AcroForm')
        if isinstance(form, pikepdf.Dictionary):
            yield from isolated(additional_actions(form))
            yield from isolated(field_actions(form.get('/Fields', [])))
        outlines = root.get('/Outlines')
        if isinstance(outlines, pikepdf.Dictionary) and outlines.get('/First') is not None:
            yield from outline_actions(outlines['/First'])

    def external_actions():
        """Inspect known static targets on external actions without following them."""
        supported_keys = frozenset(('/URI', '/F', '/UF', '/DOS', '/Mac', '/Unix', '/Win',
                                    '/D', '/N', '/P', '/T'))
        external_types = frozenset(('/URI', '/GoToR', '/GoToE', '/Launch',
                                    '/SubmitForm', '/ImportData', '/Named'))
        seen = set()

        def target_value(value, action, page_number, depth=0):
            tick(depth)
            if isinstance(value, pikepdf.String):
                yield from located_value(action, 'external_action_target', page_number,
                                         str(value))
            elif isinstance(value, pikepdf.Name):
                yield from located_value(action, 'external_action_target', page_number,
                                         str(value)[1:])
            elif isinstance(value, pikepdf.Array):
                for child in value:
                    yield from target_value(child, action, page_number, depth + 1)
            elif isinstance(value, pikepdf.Dictionary):
                for key in supported_keys:
                    child = value.get(key)
                    if child is not None:
                        yield from target_value(child, action, page_number, depth + 1)

        def visit(action, page_number=None, depth=0):
            tick(depth)
            if isinstance(action, pikepdf.Array):
                for child in action:
                    yield from visit(child, page_number, depth + 1)
            elif isinstance(action, pikepdf.Dictionary):
                identity = action.objgen
                if identity != (0, 0):
                    if identity in seen:
                        return
                    seen.add(identity)
                action_type = str(action.get('/S', ''))
                if action_type in external_types:
                    reference(action, 'external_action_target', page_number)
                    for key in supported_keys:
                        value = action.get(key)
                        if value is not None:
                            yield from target_value(value, action, page_number)
                    representation(action, 'external_actions', page_number, 'partial',
                                   'external_action_target_not_followed', metadata=True)
                next_action = action.get('/Next')
                if next_action is not None:
                    yield from visit(next_action, page_number, depth + 1)

        def actions_in(container, page_number=None):
            yield from visit(container.get('/A'), page_number)
            additional = container.get('/AA')
            if isinstance(additional, pikepdf.Dictionary):
                for _, action in additional.items():
                    yield from visit(action, page_number)

        root = pdf.Root
        yield from visit(root.get('/OpenAction'))
        yield from actions_in(root)
        for page_number, page in enumerate(pdf.pages, 1):
            yield from actions_in(page.obj, page_number)
            for annotation in page.obj.get('/Annots', []):
                yield from actions_in(annotation, page_number)
        form = root.get('/AcroForm')
        if isinstance(form, pikepdf.Dictionary):
            yield from actions_in(form)
            pending = list(form.get('/Fields', []))
            while pending:
                field = pending.pop()
                tick()
                if isinstance(field, pikepdf.Dictionary):
                    yield from actions_in(field)
                    pending.extend(field.get('/Kids', []))
        outlines = root.get('/Outlines')
        if isinstance(outlines, pikepdf.Dictionary):
            pending = [outlines.get('/First')]
            seen_outline = set()
            while pending:
                node = pending.pop()
                if node is None:
                    continue
                tick()
                identity = node.objgen if isinstance(node, pikepdf.Dictionary) else (0, 0)
                if identity != (0, 0):
                    if identity in seen_outline:
                        continue
                    seen_outline.add(identity)
                if isinstance(node, pikepdf.Dictionary):
                    yield from actions_in(node)
                    pending.extend((node.get('/First'), node.get('/Next')))

        names = root.get('/Names')
        if isinstance(names, pikepdf.Dictionary):
            # Named destinations can lead to remote files through GoToE actions;
            # JavaScript name-tree traversal is handled in its own family.
            yield from visit(names.get('/GoToE'))

    def optional_content():
        properties = pdf.Root.get('/OCProperties')
        if properties is None:
            return
        if not isinstance(properties, pikepdf.Dictionary):
            raise ValueError('unsupported optional content properties')
        reference(properties, 'optional_content_properties')
        representation(properties, 'optional_content', None, 'unsupported',
                       'optional_layer_content_not_independently_inspected', metadata=True)
        for group in properties.get('/OCGs', []):
            tick()
            if not isinstance(group, pikepdf.Dictionary):
                raise ValueError('unsupported optional content group')
            reference(group, 'optional_content_name')
            yield from value_strings(group.get('/Name'), 'optional_content_name', None)
            representation(group, 'optional_content', None, 'unsupported',
                           'optional_layer_content_not_independently_inspected', metadata=True)

    def form_values():
        visited.clear()
        form = pdf.Root.get('/AcroForm')
        if form is not None:
            yield from walk(form.get('/Fields', []), 'form_value', ('/V', '/DV'))
        # Some exports retain widget values outside the AcroForm field tree.
        for page in pdf.pages:
            for annotation in page.obj.get('/Annots', []):
                if annotation.get('/Subtype') == pikepdf.Name.Widget:
                    yield from isolated(walk(annotation, 'form_value', ('/V', '/DV')))

    def xfa_forms():
        """Scan bounded static XFA packet strings without evaluating XFA logic."""
        form = pdf.Root.get('/AcroForm')
        if not isinstance(form, pikepdf.Dictionary):
            return
        xfa = form.get('/XFA')
        if xfa is None:
            return
        reference(form, 'xfa_forms')
        representation(form, 'xfa_forms', None, 'partial',
                       'xfa_dynamic_rendering_not_evaluated', content=True, metadata=True)

        def packet_values(packet, packet_name, depth=0):
            nonlocal nodes
            tick(depth)
            if isinstance(packet, pikepdf.Stream):
                data = packet.read_bytes()
            elif isinstance(packet, pikepdf.String):
                data = str(packet).encode('utf-8')
                if not data.lstrip().startswith(b'<'):
                    yield from located_value(packet, 'xfa_value', None, str(packet))
                    return
            else:
                raise ValueError('unsupported XFA packet representation')
            try:
                root = safe_xml(data)
            except ET.ParseError:
                label = str(packet_name).strip().lstrip('<').removeprefix('/')
                fragment = data.lstrip()
                if label.startswith('xdp:xdp') and fragment.startswith(b'<?xml') and b'<xdp:xdp' in fragment and b'</xdp:xdp' not in fragment:
                    root = safe_xml(data + b'</xdp:xdp>')
                elif label.startswith('xdp:xdp') and fragment.startswith(b'</xdp:xdp'):
                    root = safe_xml(b'<xdp:xdp xmlns:xdp="urn:pdfproof:xdp">' + data)
                else:
                    raise
            for element in root.iter():
                nodes += 1
                if nodes > max_nodes:
                    raise ValueError('object traversal limit')
                for value in (element.text, element.tail):
                    if value:
                        yield from located_value(packet, 'xfa_value', None, value)
                for value in element.attrib.values():
                    yield from located_value(packet, 'xfa_attribute', None, value)
                if len(element) and ((element.text or '').strip() or
                                     any((child.tail or '').strip() for child in element)):
                    yield from located_value(packet, 'xfa_mixed_text', None,
                                             ''.join(element.itertext()))

        if isinstance(xfa, (pikepdf.Stream, pikepdf.String)):
            yield from packet_values(xfa, '')
            return
        if not isinstance(xfa, pikepdf.Array) or len(xfa) % 2:
            raise ValueError('unsupported XFA packet list')
        for index in range(0, len(xfa), 2):
            name, packet = xfa[index], xfa[index + 1]
            if not isinstance(name, pikepdf.String):
                raise ValueError('unsupported XFA packet name')
            yield from located_value(form, 'xfa_packet_name', None, str(name))
            yield from packet_values(packet, str(name))

    def form_metadata():
        visited.clear()
        form = pdf.Root.get('/AcroForm')
        keys = ('/T', '/TU', '/TM', '/Opt')
        if form is not None:
            yield from walk(form.get('/Fields', []), 'form_metadata', keys)
        for page in pdf.pages:
            for annotation in page.obj.get('/Annots', []):
                if annotation.get('/Subtype') == pikepdf.Name.Widget:
                    yield from isolated(walk(annotation, 'form_metadata', keys))

    def structure_replacement_text():
        visited.clear()
        structure = pdf.Root.get('/StructTreeRoot')
        if structure is not None:
            yield from walk(structure, 'structure_actual_text', ('/ActualText',))

    def structure_alt_text():
        visited.clear()
        structure = pdf.Root.get('/StructTreeRoot')
        if structure is not None:
            yield from walk(structure, 'structure_alt_text', ('/Alt',))

    try:
        for family in (document_info, attachment_fields, annotations, link_uris, bookmarks,
                       javascript_actions, external_actions, xmp, page_marked_content, form_values, xfa_forms, form_metadata,
                       structure_replacement_text, structure_alt_text, annotation_appearances,
                       optional_content):
            started = perf_counter()
            before = errors
            before_limitations = limitations
            count = 0
            finished = False
            try:
                for item in isolated(family()):
                    count += 1
                    if on_value_reference is not None:
                        on_value_reference(pending_value_reference)
                    pending_value_reference = None
                    yield item
                finished = errors == before
            finally:
                if on_family is not None:
                    limited = limitations > before_limitations
                    on_family({'family': family.__name__,
                               'status': 'partial' if finished and limited else 'completed' if finished and count else 'skipped' if finished else 'failed',
                               'applicable': True if limited else bool(count) if finished else True if count else None,
                               'reason': 'unsupported_representations_remain' if finished and limited else 'selected_strings_inspected' if finished and count else
                                         'no_selected_strings_observed' if finished else 'family_inspection_incomplete',
                               'presence_check_completed': finished,
                               'strings_inspected': count,
                               'duration_seconds': perf_counter() - started})
    except BudgetExhausted:
        on_error('object_traversal_limit')
