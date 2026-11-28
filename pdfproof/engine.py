"""Bounded document inventory. Analysis modules are not yet implemented."""
import hashlib
import multiprocessing
from pathlib import Path
import queue

import pikepdf
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from .object_fields import object_strings
from .matching import counts, normalized_with_spans
from .discovery import ContactDiscovery
from .accessibility import structure_findings
from .locations import exact_locations, normalized_locations
from .order import compare_order
from .inventory import attachments
from .overlays import observe


def _inventory(path, max_bytes, max_pages, checks, terms, match_mode, baseline, output):
    try:
        file = Path(path)
        if file.stat().st_size > max_bytes:
            output.put({'error': 'file_size_limit'})
            return
        digest = hashlib.sha256()
        with file.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
        findings = []
        with pikepdf.open(file) as pdf:
            pages = len(pdf.pages)
            if pages > max_pages:
                output.put({'sha256': digest.hexdigest(), 'error': 'page_count_limit'})
                return
            root = pdf.Root
            inventory = {'pages': pages, 'tagged': '/StructTreeRoot' in root,
                         'language_present': bool(root.get('/Lang')),
                         'attachments_present': bool(root.get('/Names', {}).get('/EmbeddedFiles')),
                         'bookmarks_present': '/Outlines' in root}
            if 'accessibility' in checks:
                findings.extend(structure_findings(inventory))
            inventory['link_annotations'] = sum(
                1 for page in pdf.pages for annotation in page.obj.get('/Annots', [])
                if annotation.get('/Subtype') == pikepdf.Name.Link)
            inventory.update(attachments(pdf))
            inventory['attachments_present'] = (inventory['attachments_present'] or
                                                any(inventory['embedded_references_by_source'].values()))
            if 'privacy' in checks and terms:
                for source, page_number, text in object_strings(pdf):
                    for term_index, count in enumerate(counts(text, terms, match_mode), 1):
                        if count:
                            findings.append({'module': 'privacy', 'rule_id': 'PRIV-TERM-001',
                                             'result_type': 'confirmed_match', 'severity': 'high',
                                             'source': source, 'page': page_number,
                                             'term_index': term_index, 'count': count, 'match_mode': match_mode,
                                             'description': 'A supplied term was found in a PDF field.',
                                             'action': 'Remove the sensitive content in the source document and export again.'})
        if checks:
            discovery = ContactDiscovery() if 'privacy' in checks else None
            page_coverage = []
            document = pdfium.PdfDocument(file)
            try:
                for page_index in range(len(document)):
                    page = document[page_index]
                    text_page = page.get_textpage()
                    try:
                        text = text_page.get_text_range()
                        if not text.strip():
                            image_detected = False
                            for obj_index, obj in enumerate(page.get_objects(max_depth=15)):
                                if obj_index >= 10000:
                                    raise ValueError('page object limit')
                                if obj.type == pdfium_raw.FPDF_PAGEOBJ_IMAGE:
                                    image_detected = True
                            reason = ('no_native_text_image_detected_ocr_disabled' if image_detected
                                      else 'no_native_text_ocr_disabled')
                            page_coverage.append({'page': page_index + 1, 'reason': reason})
                        if discovery is not None:
                            findings.extend(discovery.inspect_page(text, page_index + 1))
                        match_counts = counts(text, terms if discovery is not None else (), match_mode)
                        mapping = normalized_with_spans(text) if match_mode == 'normalized' and any(match_counts) else None
                        for term_index, count in enumerate(match_counts, 1):
                            if count:
                                finding = {'module': 'privacy', 'rule_id': 'PRIV-TERM-001',
                                           'result_type': 'confirmed_match', 'severity': 'high',
                                           'source': 'page_text', 'page': page_index + 1,
                                           'term_index': term_index, 'count': count, 'match_mode': match_mode,
                                           'description': 'A supplied term was found in page text.',
                                           'action': 'Remove the sensitive content in the source document and export again.'}
                                if match_mode == 'exact':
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
                        if discovery is not None:
                            findings.extend(observe(page, [f for f in findings if f.get('page') == page_index + 1], page_index + 1))
                    finally:
                        text_page.close()
                        page.close()
            finally:
                document.close()
        order_status = 'not_requested'
        order_sequence = None
        if baseline is not None and 'accessibility' in checks:
            try:
                changes, order_sequence = compare_order(file, baseline, max_bytes=max_bytes, max_pages=max_pages)
                order_status = 'compared'
                if changes:
                    findings.append({'module': 'accessibility', 'rule_id': 'A11Y-ORDER-001',
                                     'result_type': 'review', 'severity': 'high', 'source': 'tag_structure',
                                     'page': None, 'description': 'Tagged reading order or content changed.',
                                     'action': 'Compare the tagged sequence against the approved document.',
                                     'changes': changes})
            except Exception:
                order_status = 'unresolved_tag_mapping_or_baseline'
        output.put({'sha256': digest.hexdigest(), 'inventory': inventory, 'findings': findings,
                    'page_coverage': page_coverage, 'reading_order': {'status': order_status, 'sequence': order_sequence,
                                                                   'approval': 'not_verified' if baseline is not None else 'not_requested'}})
    except Exception:
        # Parser exceptions may include document-derived values; never serialize them.
        output.put({'error': 'unreadable_or_invalid_pdf'})


def inspect_file(path, checks, *, terms=(), match_mode='exact', baseline=None, timeout=30, max_bytes=100 * 1024 * 1024, max_pages=1000):
    ctx = multiprocessing.get_context('spawn')
    output = ctx.Queue(maxsize=1)
    process = ctx.Process(target=_inventory, args=(str(path), max_bytes, max_pages, checks, terms, match_mode, baseline, output))
    process.start()
    try:
        result = output.get(timeout=timeout)
    except queue.Empty:
        result = {'error': 'worker_timeout' if process.is_alive() else 'worker_failed'}
    if process.is_alive():
        process.terminate()
    process.join()
    output.close()
    output.join_thread()
    result['file'] = str(path)
    result['coverage'] = {
        name: {'status': ('failed' if 'error' in result else 'partial') if name in checks else 'skipped',
               'reason': (result.get('error', 'validation_and_reading_order_incomplete' if name == 'accessibility' else 'inspection_incomplete') if name in checks else 'not_requested')}
        for name in ('privacy', 'accessibility')
    }
    result.setdefault('findings', [])
    if 'privacy' in checks and 'error' not in result:
        result['coverage']['privacy']['stages'] = {
            'native_text': {'status': 'completed', 'reason': 'native_text_extracted'},
            'object_fields': {'status': 'partial', 'reason': 'unsupported_fields_remain'},
            'overlay_assessment': {'status': 'partial', 'reason': 'limited_top_level_rectangles'},
            'ocr': {'status': 'skipped', 'reason': 'ocr_disabled'},
        }
    if 'accessibility' in checks and 'error' not in result:
        status = result.get('reading_order', {}).get('status', 'not_requested')
        result['coverage']['accessibility']['stages'] = {
            'catalog_presence': {'status': 'completed', 'reason': 'presence_checked'},
            'reading_order': {'status': 'partial' if status == 'compared' else 'skipped' if status == 'not_requested' else 'failed',
                              'reason': 'limited_tag_mapping' if status == 'compared' else status},
            'verapdf': {'status': 'skipped', 'reason': 'not_requested'},
        }
    return result
