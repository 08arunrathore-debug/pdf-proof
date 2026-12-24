"""Optional local rendered-page OCR. Recognized text never leaves this module.

OCR observations are review items, never proof that a PDF is safe. Poppler and
Tesseract are explicit local executables; neither is installed automatically.
"""
from pathlib import Path
import re
import sys
import subprocess
import tempfile
import time

from .matching import counts

MAX_PAGES = 25
MAX_OUTPUT = 8 * 1024 * 1024


def inspect_ocr(path, pages, terms, match_mode, executable, renderer=None, timeout=30,
                languages='eng', data_dir=None, orientations='upright'):
    findings = []
    if orientations not in ('upright', 'quarter-turns'):
        return {'status': 'failed', 'reason': 'ocr_invalid_orientations'}, findings
    rotations = (0,) if orientations == 'upright' else (0, 90, 180, 270)
    if not re.fullmatch(r'[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*', languages):
        return {'status': 'failed', 'reason': 'ocr_invalid_languages'}, findings
    if data_dir is not None:
        data_dir = Path(data_dir).resolve()
        if not all((data_dir / (lang + '.traineddata')).is_file() for lang in languages.split('+')):
            return {'status': 'failed', 'reason': 'ocr_language_data_unavailable'}, findings
    if not terms:
        return {'status': 'skipped', 'reason': 'no_terms_supplied'}, findings
    deadline = time.monotonic() + timeout
    completed = 0
    stage = {'status': 'partial', 'reason': 'rendered_pages_ocr_only', 'pages_inspected': 0}
    with tempfile.TemporaryDirectory(prefix='pdfproof-ocr-') as directory:
        prefix = Path(directory) / 'page'
        output = Path(directory) / 'recognized.txt'
        for page in range(1, min(pages, MAX_PAGES) + 1):
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired('ocr', timeout)
                image = prefix.with_suffix('.pgm')
                # A successful exit is not evidence of fresh output. Never scan
                # an earlier page's raster if this render writes nothing.
                image.unlink(missing_ok=True)
                command = ([str(renderer), '-f', str(page), '-l', str(page), '-singlefile',
                            '-scale-to', '2400', '-gray', str(Path(path).resolve()), str(prefix)]
                           if renderer is not None else
                           [sys.executable, '-m', 'pdfproof.ocr_render', str(Path(path).resolve()),
                            str(page), str(image)])
                rendered = subprocess.run(
                    command,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=remaining, check=False)
                image = prefix.with_suffix('.pgm')
                if rendered.returncode or not image.is_file() or image.stat().st_size > MAX_OUTPUT:
                    stage.update(status='failed', reason='ocr_render_failed')
                    break
                page_matches = {}
                for rotation in rotations:
                    selected_image = image
                    if rotation:
                        from PIL import Image
                        selected_image = prefix.with_name('rotated.pgm')
                        # Own the stream explicitly: Pillow's PGM decoder can
                        # retain its backing file after the image context exits.
                        # Windows requires that handle closed before cleanup.
                        with image.open('rb') as image_stream:
                            with Image.open(image_stream) as original:
                                rotated = original.rotate(rotation, expand=True, fillcolor=255)
                                try:
                                    rotated.save(selected_image)
                                finally:
                                    rotated.close()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired('ocr', timeout)
                    with output.open('wb') as stream:
                        command = [str(executable), str(selected_image), 'stdout', '-l', languages, '--oem', '1']
                        if data_dir is not None:
                            command += ['--tessdata-dir', str(data_dir)]
                        recognized = subprocess.run(
                            command, stdout=stream, stderr=subprocess.DEVNULL,
                            timeout=remaining, check=False)
                    if recognized.returncode or output.stat().st_size > MAX_OUTPUT:
                        stage.update(status='failed', reason='ocr_execution_failed')
                        break
                    text = output.read_text(encoding='utf-8')
                    for index, count in enumerate(counts(text, terms, match_mode), 1):
                        if not count:
                            continue
                        # Candidates observe the same page; do not add their
                        # counts as if rotations were independent occurrences.
                        if index in page_matches:
                            finding = page_matches[index]
                            finding['count'] = max(finding['count'], count)
                            if orientations != 'upright':
                                finding['rotation_candidates_degrees'].append(rotation)
                            continue
                        finding = {
                            'module': 'privacy', 'rule_id': 'PRIV-OCR-001',
                            'result_type': 'review', 'severity': 'high', 'source': 'rendered_page_ocr',
                            'page': page, 'term_index': index, 'count': count, 'match_mode': match_mode,
                            'bounds': None,
                            'description': 'OCR recognized a possible supplied term in the rendered page.',
                            'action': 'Review the original page; OCR can misread or miss content.'}
                        if orientations != 'upright':
                            finding['rotation_candidates_degrees'] = [rotation]
                        page_matches[index] = finding
                        findings.append(finding)
                if stage['status'] == 'failed':
                    break
                completed += 1
            except subprocess.TimeoutExpired:
                stage.update(status='failed', reason='ocr_timeout')
                break
            except FileNotFoundError:
                stage.update(status='failed', reason='ocr_executable_unavailable')
                break
            except (OSError, UnicodeError, ValueError):
                stage.update(status='failed', reason='ocr_output_unresolved')
                break
    if orientations != 'upright':
        stage['orientations'] = orientations
        stage['rotation_count_policy'] = 'maximum_per_term_per_page; not summed'
    stage['pages_inspected'] = completed
    if stage['status'] == 'partial' and pages > MAX_PAGES:
        stage['reason'] = 'ocr_page_limit'
    return stage, findings
