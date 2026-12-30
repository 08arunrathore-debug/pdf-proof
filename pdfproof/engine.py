"""Bounded independent PDF inspections with explicit incomplete coverage."""
import hashlib
import multiprocessing
from pathlib import Path
import queue
import unicodedata
from time import perf_counter

import pikepdf
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from .object_fields import FIELD_FAMILY_NAMES, object_strings
from .matching import counts, normalized_with_spans
from .discovery import ContactDiscovery
from .accessibility import structure_findings
from .locations import exact_locations, normalized_locations
from .order import compare_order
from .inventory import attachments
from .overlays import observe
from .ocr import inspect_ocr

PAGE_OBJECT_MAX_DEPTH = 15
WORKER_TERMINATE_GRACE_SECONDS = 2


def _inventory(path, max_bytes, max_pages, checks, terms, match_mode, baseline, scope, output):
    findings = []
    fingerprint = None
    stage_timings = {}
    stage_observations = {}
    strict_native = scope in ('native-text', 'standard-privacy')
    try:
        file = Path(path)
        if file.stat().st_size > max_bytes:
            output.put({'error': 'file_size_limit'})
            return
        digest = hashlib.sha256()
        total = 0
        with file.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                total += len(chunk)
                if total > max_bytes:
                    output.put({'error': 'file_size_limit'})
                    return
                digest.update(chunk)
        fingerprint = digest.hexdigest()
        object_fields_error = None
        contact_discovery_error = None
        overlay_assessment_error = None
        with pikepdf.open(file) as pdf:
            pages = len(pdf.pages)
            if pages > max_pages:
                output.put({'sha256': digest.hexdigest(), 'error': 'page_count_limit'})
                return
            root = pdf.Root
            names = root.get('/Names')
            inventory = {'pages': pages, 'tagged': '/StructTreeRoot' in root,
                         'language_present': bool(root.get('/Lang')),
                         'attachments_present': bool(names.get('/EmbeddedFiles')) if isinstance(names, pikepdf.Dictionary) else False,
                         'bookmarks_present': '/Outlines' in root}
            if 'accessibility' in checks:
                started = perf_counter()
                findings.extend(structure_findings(inventory))
                stage_timings['catalog_presence'] = perf_counter() - started
            try:
                inventory['link_annotations'] = sum(
                    1 for page in pdf.pages for annotation in page.obj.get('/Annots', [])
                    if annotation.get('/Subtype') == pikepdf.Name.Link)
            except Exception:
                inventory['link_annotations'] = None
                inventory['link_inventory_status'] = 'failed'
                inventory['link_inventory_reason'] = 'link_inventory_unresolved'
            try:
                inventory.update(attachments(pdf))
                inventory['attachments_present'] = (inventory['attachments_present'] or
                                                    any(inventory['embedded_references_by_source'].values()))
                inventory['attachment_inventory_status'] = 'completed'
            except Exception:
                # A malformed name tree or file reference must not suppress
                # independent page and object-field findings.
                inventory['attachments_present'] = None
                inventory['embedded_references_by_source'] = None
                inventory['embedded_file_contents_inspected'] = False
                inventory['attachment_inventory_status'] = 'failed'
                inventory['attachment_inventory_reason'] = 'attachment_inventory_unresolved'
            if 'privacy' in checks and terms and scope != 'native-text':
                started = perf_counter()
                object_errors = []
                source_counts = {}
                references, families, seen_references = [], [], set()
                references_truncated = False
                representations = []
                representations_truncated = False
                representation_limited = False
                value_reference = None

                def record_value_reference(ref):
                    nonlocal value_reference
                    value_reference = ref

                def record_representation(observation):
                    nonlocal representations_truncated, representation_limited
                    representation_limited |= observation['status'] in ('partial', 'unsupported')
                    if len(representations) < 256:
                        representations.append(observation)
                    else:
                        representations_truncated = True

                def record_reference(ref):
                    nonlocal references_truncated
                    identity = (ref['source'], ref['page'], ref['object_number'], ref['generation'])
                    if identity not in seen_references:
                        if len(references) < 256:
                            seen_references.add(identity)
                            references.append(ref)
                        else:
                            references_truncated = True
                try:
                    for source, page_number, text in object_strings(pdf, on_error=object_errors.append,
                            on_reference=record_reference, on_family=families.append,
                            on_representation=record_representation,
                            on_value_reference=record_value_reference):
                        source_counts[source] = source_counts.get(source, 0) + 1
                        for term_index, count in enumerate(counts(text, terms, match_mode), 1):
                            if count:
                                findings.append({'module': 'privacy', 'rule_id': 'PRIV-TERM-001',
                                                 'result_type': 'confirmed_match', 'severity': 'high',
                                                 'source': source, 'page': page_number,
                                                 **({'object_reference': value_reference} if value_reference else {}),
                                                 'term_index': term_index, 'count': count, 'match_mode': match_mode,
                                                 'description': 'A supplied term was found in a PDF field.',
                                                 'action': 'Remove the sensitive content in the source document and export again.'})
                except Exception:
                    object_errors.append('object_fields_unresolved')
                if object_errors:
                    object_fields_error = next((reason for reason in (
                        'object_traversal_limit', 'appearance_count_limit',
                        'appearance_traversal_limit', 'appearance_serialization_limit',
                        'appearance_text_limit') if reason in object_errors), 'object_fields_unresolved')
                stage_timings['object_fields'] = perf_counter() - started
                inventory_failed = any(inventory.get(f'{kind}_inventory_status') == 'failed'
                                       for kind in ('attachment', 'link'))
                absence_verified = (not object_fields_error and not inventory_failed and not representation_limited and
                    set(f['family'] for f in families) == FIELD_FAMILY_NAMES and
                    all(f['presence_check_completed'] and f['applicable'] is False for f in families))
                stage_observations['object_fields'] = {
                    'status': 'failed' if object_fields_error or inventory_failed else 'partial' if representation_limited else 'completed',
                    'reason': object_fields_error or ('object_inventory_unresolved' if inventory_failed else 'unsupported_representations_remain' if representation_limited else 'selected_field_traversal_completed'),
                    'scope': 'selected_reachable_string_fields_v4',
                    'strings_inspected': sum(source_counts.values()),
                    'sources': source_counts,
                    'absence_verified': absence_verified,
                    'families': families, 'references': references,
                    'representations': representations,
                    'representations_truncated': representations_truncated, 'representation_limit': 256,
                    'references_truncated': references_truncated, 'reference_limit': 256,
                    'exclusions': ['embedded_payloads', 'prior_revisions', 'unselected_dictionary_keys',
                                   'unsupported_value_types', 'visual_appearance_certification']}
        if checks:
            native_started = perf_counter()
            contact_seconds = overlay_seconds = 0.0
            discovery = ContactDiscovery() if 'privacy' in checks and scope != 'native-text' else None
            page_coverage = []
            page_object_inventory = []
            document = pdfium.PdfDocument(file)
            try:
                for page_index in range(len(document)):
                    page = document[page_index]
                    text_page = page.get_textpage()
                    try:
                        text = text_page.get_text_range()
                        if 'privacy' in checks and any(unicodedata.bidirectional(char) in ('R', 'AL') for char in text):
                            page_coverage.append({'page': page_index + 1,
                                                  'reason': 'bidirectional_text_mapping_not_verified'})
                        image_detected = False
                        form_detected = False
                        text_mapping_unresolved = False
                        object_inspection_unresolved = False
                        form_depth_limit = False
                        object_counts = {'text': 0, 'image': 0, 'form': 0,
                                         'path': 0, 'shading': 0, 'other': 0}
                        try:
                            for obj_index, obj in enumerate(page.get_objects(max_depth=PAGE_OBJECT_MAX_DEPTH, textpage=text_page)):
                                if obj_index >= 10000:
                                    raise ValueError('page object limit')
                                if obj.type == pdfium_raw.FPDF_PAGEOBJ_IMAGE:
                                    image_detected = True
                                    object_counts['image'] += 1
                                elif obj.type == pdfium_raw.FPDF_PAGEOBJ_FORM:
                                    form_detected = True
                                    object_counts['form'] += 1
                                    # PDFium's iterator silently stops descending at max_depth.
                                    # An empty form at the boundary is fully inspected, but a
                                    # populated one may hide images or other content.
                                    if obj.level == PAGE_OBJECT_MAX_DEPTH - 1:
                                        child_count = pdfium_raw.FPDFFormObj_CountObjects(obj)
                                        if child_count < 0:
                                            raise ValueError('form object count unavailable')
                                        form_depth_limit |= child_count > 0
                                elif obj.type == pdfium_raw.FPDF_PAGEOBJ_TEXT:
                                    object_counts['text'] += 1
                                    if strict_native:
                                        try:
                                            obj_text = obj.extract()
                                            if not obj_text or '\ufffd' in obj_text or obj_text not in text:
                                                text_mapping_unresolved = True
                                        except Exception:
                                            text_mapping_unresolved = True
                                elif obj.type == pdfium_raw.FPDF_PAGEOBJ_PATH:
                                    object_counts['path'] += 1
                                elif obj.type == pdfium_raw.FPDF_PAGEOBJ_SHADING:
                                    object_counts['shading'] += 1
                                else:
                                    object_counts['other'] += 1
                        except Exception:
                            if strict_native:
                                raise
                            object_inspection_unresolved = True
                        page_object_inventory.append({
                            'page': page_index + 1,
                            'status': ('failed' if object_inspection_unresolved else
                                       'partial' if form_depth_limit else 'completed'),
                            'reason': ('page_object_inventory_unresolved' if object_inspection_unresolved else
                                       'page_form_depth_limit' if form_depth_limit else 'object_presence_counted'),
                            'counts_complete': not (object_inspection_unresolved or form_depth_limit),
                            'native_text_present': bool(text.strip()),
                            'object_counts': object_counts,
                            'object_contents_inspected': False,
                            'image_only_candidate': (None if object_inspection_unresolved or form_depth_limit else
                                                     bool(image_detected and not text.strip())),
                        })
                        if not text.strip() or strict_native or 'privacy' in checks:
                            if strict_native and image_detected:
                                page_coverage.append({'page': page_index + 1, 'reason': 'image_content_not_inspected'})
                            elif strict_native and form_detected:
                                page_coverage.append({'page': page_index + 1, 'reason': 'nested_form_outside_scope'})
                            elif strict_native and text_mapping_unresolved:
                                page_coverage.append({'page': page_index + 1, 'reason': 'text_mapping_unresolved'})
                            elif object_inspection_unresolved:
                                page_coverage.append({'page': page_index + 1, 'reason': 'page_object_inspection_unresolved'})
                            elif not text.strip():
                                reason = ('no_native_text_image_detected_ocr_disabled' if image_detected
                                          else 'no_native_text_ocr_disabled')
                                page_coverage.append({'page': page_index + 1, 'reason': reason})
                            elif image_detected and 'privacy' in checks:
                                page_coverage.append({'page': page_index + 1, 'reason': 'image_content_not_inspected'})
                            if form_depth_limit and 'privacy' in checks:
                                page_coverage.append({'page': page_index + 1, 'reason': 'page_form_depth_limit'})
                        if discovery is not None:
                            started = perf_counter()
                            try:
                                findings.extend(discovery.inspect_page(text, page_index + 1))
                            except Exception:
                                contact_discovery_error = 'contact_discovery_unresolved'
                            contact_seconds += perf_counter() - started
                        match_counts = counts(text, terms if 'privacy' in checks else (), match_mode)
                        mapping = normalized_with_spans(text) if match_mode == 'normalized' and any(match_counts) else None
                        for term_index, count in enumerate(match_counts, 1):
                            if count:
                                finding = {'module': 'privacy', 'rule_id': 'PRIV-TERM-001',
                                           'result_type': 'confirmed_match', 'severity': 'high',
                                           'source': 'page_text', 'page': page_index + 1,
                                           'term_index': term_index, 'count': count, 'match_mode': match_mode,
                                           'description': 'A supplied term was found in page text.',
                                           'action': 'Remove the sensitive content in the source document and export again.'}
                                if any(unicodedata.bidirectional(char) in ('R', 'AL') for char in terms[term_index - 1]):
                                    finding['bounds'] = None
                                    finding['location_reason'] = 'bidirectional_text_mapping_not_verified'
                                elif match_mode == 'exact':
                                    try:
                                        finding['bounds'] = exact_locations(page, text_page, terms[term_index - 1], count)
                                    except Exception:
                                        finding['bounds'] = None
                                elif match_mode == 'normalized':
                                    try:
                                        finding['bounds'] = normalized_locations(page, text_page, text, terms[term_index - 1], mapping, count)
                                    except Exception:
                                        finding['bounds'] = None
                                findings.append(finding)
                        if discovery is not None and scope != 'native-text':
                            started = perf_counter()
                            try:
                                findings.extend(observe(page, [f for f in findings if f.get('page') == page_index + 1], page_index + 1))
                            except Exception:
                                overlay_assessment_error = 'overlay_assessment_unresolved'
                            overlay_seconds += perf_counter() - started
                    finally:
                        text_page.close()
                        page.close()
            finally:
                document.close()
            inventory['page_object_inventory'] = page_object_inventory
            stage_timings['native_text'] = max(0, perf_counter() - native_started - contact_seconds - overlay_seconds)
            if discovery is not None:
                stage_timings['contact_discovery'] = contact_seconds
                stage_timings['overlay_assessment'] = overlay_seconds
        order_status = 'not_requested'
        order_sequence = None
        order_alignment = None
        if baseline is not None and 'accessibility' in checks:
            started = perf_counter()
            try:
                changes, order_sequence, classification, order_alignment = compare_order(file, baseline, max_bytes=max_bytes, max_pages=max_pages)
                order_status = 'compared'
                if order_alignment == 'page_mcid_assisted':
                    findings.append({'module': 'accessibility', 'rule_id': 'A11Y-ORDER-002',
                                     'result_type': 'review', 'severity': 'medium', 'source': 'tag_structure',
                                     'page': None, 'description': 'Repeated blocks were aligned using page and MCID references.',
                                     'action': 'Review the tagged sequence; exporters may reassign those references.'})
                if changes:
                    findings.append({'module': 'accessibility', 'rule_id': 'A11Y-ORDER-001',
                                     'result_type': 'review', 'severity': 'high', 'source': 'tag_structure',
                                     'page': None, 'description': 'Tagged reading order or content changed.',
                                     'action': 'Compare the tagged sequence against the approved document.',
                                     'changes': changes, 'classification': classification})
            except OSError:
                order_status = 'baseline_unavailable'
            except ValueError as exc:
                order_status = {
                    'unsupported object reference': 'unsupported_object_reference',
                    'unresolved annotation page mapping': 'unresolved_annotation_mapping',
                    'unresolved widget page mapping': 'unresolved_widget_page_mapping',
                    'repeated or direct widget reference': 'ambiguous_widget_reference',
                    'unresolved widget field mapping': 'unresolved_widget_field_mapping',
                    'ambiguous duplicate blocks': 'ambiguous_duplicate_blocks',
                    'unsupported nested content': 'unsupported_nested_content',
                    'unsupported nested content operator': 'unsupported_nested_content',
                    'nested MCIDs are unsupported': 'nested_mcids_unsupported',
                    'repeated marked content': 'repeated_marked_content',
                    'cyclic or direct form content': 'cyclic_or_direct_form_content',
                    'unsupported replacement text': 'ambiguous_replacement_text',
                    'unresolved replacement text mapping': 'ambiguous_replacement_text',
                    'baseline size limit': 'baseline_size_limit',
                    'baseline page limit': 'baseline_page_limit',
                }.get(str(exc), 'unresolved_tag_mapping')
            except Exception:
                order_status = 'unresolved_tag_mapping'
            stage_timings['reading_order'] = perf_counter() - started
        output.put({'sha256': digest.hexdigest(), 'inventory': inventory, 'findings': findings,
                    'stage_timings': stage_timings,
                    'stage_observations': stage_observations,
                    'page_coverage': page_coverage, 'scope': scope, 'object_fields_error': object_fields_error,
                    'contact_discovery_error': contact_discovery_error, 'overlay_assessment_error': overlay_assessment_error,
                    'reading_order': {'status': order_status, 'sequence': order_sequence, 'alignment': order_alignment,
                                                                   'approval': 'not_verified' if baseline is not None else 'not_requested'}})
    except pikepdf.PasswordError:
        output.put({'error': 'encrypted_or_password_required'})
    except Exception:
        # Parser exceptions may include document-derived values; never serialize them.
        result = {'error': 'unreadable_or_invalid_pdf', 'findings': findings}
        if fingerprint is not None:
            result['sha256'] = fingerprint
        output.put(result)


def stop_worker(process):
    """Bound worker shutdown and escalate when native parsing ignores terminate."""
    if process.is_alive():
        try:
            process.terminate()
        except OSError:
            # It may have exited between is_alive() and the OS stop request.
            pass
        process.join(timeout=WORKER_TERMINATE_GRACE_SECONDS)
        if process.is_alive():
            try:
                process.kill()
            except OSError:
                pass
            process.join(timeout=WORKER_TERMINATE_GRACE_SECONDS)
    else:
        # The process is already reaped, so join is immediate.
        process.join()
    return process.is_alive()


def inspect_file(path, checks, *, terms=(), match_mode='exact', baseline=None, scope='full', timeout=30, max_bytes=100 * 1024 * 1024, max_pages=1000, ocr=None, ocr_renderer=None, ocr_languages='eng', ocr_data=None, ocr_orientations='upright'):
    ctx = multiprocessing.get_context('spawn')
    output = ctx.Queue(maxsize=1)
    process = ctx.Process(target=_inventory, args=(str(path), max_bytes, max_pages, checks, terms, match_mode, baseline, scope, output))
    process.start()
    try:
        result = output.get(timeout=timeout)
    except queue.Empty:
        result = {'error': 'worker_timeout' if process.is_alive() else 'worker_failed'}
    # A parser can be stuck in native code and ignore cooperative termination;
    # stop_worker escalates to kill while keeping the join bounded.
    termination_failed = stop_worker(process)
    output.close()
    output.join_thread()
    if termination_failed:
        result = {'error': 'worker_termination_failed'}
    result['file'] = str(path)
    result['scope'] = scope
    result['coverage'] = {
        name: {'status': ('failed' if 'error' in result else 'partial') if name in checks else 'skipped',
               'reason': (result.get('error', 'validation_and_reading_order_incomplete' if name == 'accessibility' else 'inspection_incomplete') if name in checks else 'not_requested')}
        for name in ('privacy', 'accessibility')
    }
    result.setdefault('findings', [])
    if 'privacy' in checks and 'error' in result and scope == 'native-text':
        result['coverage']['privacy']['scope'] = 'known_terms_in_native_page_text'
        result['coverage']['privacy']['stages'] = {
            'native_text': {'status': 'failed', 'reason': result['error']},
            'object_fields': {'status': 'skipped', 'reason': 'outside_selected_scope'},
            'ocr': {'status': 'skipped', 'reason': 'outside_selected_scope'},
            'overlay_assessment': {'status': 'skipped', 'reason': 'outside_selected_scope'},
        }
    if 'privacy' in checks and 'error' not in result and scope == 'native-text':
        reasons = result.get('page_coverage', [])
        result['coverage']['privacy'] = {
            'status': 'partial' if reasons else 'completed',
            'reason': 'unsupported_page_content' if reasons else 'native_text_scope_completed',
            'scope': 'known_terms_in_native_page_text',
            'stages': {
                'native_text': {'status': 'partial' if reasons else 'completed',
                                'reason': 'unsupported_page_content' if reasons else 'native_text_extracted'},
                'object_fields': {'status': 'skipped', 'reason': 'outside_selected_scope'},
                'ocr': {'status': 'skipped', 'reason': 'outside_selected_scope'},
                'overlay_assessment': {'status': 'skipped', 'reason': 'outside_selected_scope'},
            },
        }
    if 'privacy' in checks and 'error' not in result and scope != 'native-text':
        reasons = result.get('page_coverage', [])
        result['coverage']['privacy']['stages'] = {
            'native_text': {'status': 'partial' if reasons else 'completed',
                            'reason': 'unsupported_page_content' if reasons else 'native_text_extracted'},
            'object_fields': {'status': ('failed' if result.get('object_fields_error') else 'partial') if terms else 'skipped',
                              'reason': result.get('object_fields_error') or ('unsupported_fields_remain' if terms else 'no_terms_supplied')},
            'contact_discovery': {'status': 'failed' if result.get('contact_discovery_error') else 'partial',
                                  'reason': result.get('contact_discovery_error') or 'native_text_patterns_only'},
            'overlay_assessment': {'status': 'failed' if result.get('overlay_assessment_error') else 'partial',
                                   'reason': result.get('overlay_assessment_error') or 'bounded_rendered_path_observations'},
            'ocr': {'status': 'skipped', 'reason': 'ocr_disabled'},
        }
    if ocr is not None and 'privacy' in checks and scope != 'native-text' and 'error' not in result:
        started = perf_counter()
        try:
            stage, observations = inspect_ocr(path, result['inventory']['pages'], terms, match_mode,
                                              ocr, renderer=ocr_renderer, timeout=timeout,
                                              languages=ocr_languages, data_dir=ocr_data, orientations=ocr_orientations)
        except Exception:
            stage, observations = {'status': 'failed', 'reason': 'ocr_output_unresolved'}, []
        result['coverage']['privacy']['stages']['ocr'] = stage
        result.setdefault('stage_timings', {})['ocr'] = perf_counter() - started
        result['findings'].extend(observations)
    if 'accessibility' in checks and 'error' not in result:
        status = result.get('reading_order', {}).get('status', 'not_requested')
        result['coverage']['accessibility']['stages'] = {
            'catalog_presence': {'status': 'completed', 'reason': 'presence_checked'},
            'reading_order': {'status': 'partial' if status == 'compared' else 'skipped' if status == 'not_requested' else 'failed',
                              'reason': 'limited_tag_mapping' if status == 'compared' else status},
            'verapdf': {'status': 'skipped', 'reason': 'not_requested'},
        }
    if 'privacy' in checks and scope != 'native-text' and 'error' not in result:
        for field in ('attachment', 'link'):
            if result.get('inventory', {}).get(f'{field}_inventory_status') == 'failed':
                result['coverage']['privacy']['stages'][f'{field}_inventory'] = {
                    'status': 'failed', 'reason': f'{field}_inventory_unresolved'}
    return result
