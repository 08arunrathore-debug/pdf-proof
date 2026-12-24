"""Profile bounded, synthetic PDF workloads; sampled metrics are lower bounds."""
import argparse
from collections import Counter
from importlib.metadata import version
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import pikepdf
from pikepdf import Array, Dictionary, Name

SAMPLE_SECONDS = .02


def percentile95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def _font(pdf):
    return pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                         BaseFont=Name.Helvetica))


def _text_page(pdf, font, lines, page_number):
    page = pdf.add_blank_page(page_size=(612, 792))
    page.obj.Resources = Dictionary(Font=Dictionary(F1=font))
    content = []
    for index, line in enumerate(lines):
        escaped = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        content.append(f'BT /F1 9 Tf 36 {750 - (index % 75) * 9} Td ({escaped}) Tj ET')
    page.obj.Contents = pdf.make_stream(('\n'.join(content)).encode('ascii'))
    return page


def _write_text(path, page_count, lines_per_page=1, *, tagged=False):
    pdf = pikepdf.Pdf.new()
    font = _font(pdf)
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot)) if tagged else None
    sections = []
    all_elements = []
    for page_number in range(page_count):
        lines = [f'PERF-CONTROL PAGE {page_number + 1} LINE {line + 1}'
                 for line in range(lines_per_page)]
        page = _text_page(pdf, font, lines, page_number)
        if tagged:
            page.obj.StructParents = page_number
            elements = []
            stream = []
            section = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Sect,
                                                    P=root, Pg=page.obj))
            sections.append(section)
            for mcid, line in enumerate(lines):
                x_position = 36 if mcid % 2 == 0 else 315
                stream.append(f'/P <</MCID {mcid}>> BDC BT /F1 9 Tf {x_position} {750 - (mcid // 2) * 18} Td ({line}) Tj ET EMC')
                elements.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.P,
                                                             P=section, Pg=page.obj, K=mcid)))
            section.K = Array(elements)
            page.obj.Contents = pdf.make_stream(('\n'.join(stream)).encode('ascii'))
            all_elements.append((page_number, Array(elements)))
    if tagged:
        root.K = Array(sections)
        root.ParentTree = pdf.make_indirect(Dictionary(Nums=Array(
            [item for page_number, values in all_elements for item in (page_number, values)])))
        pdf.Root.StructTreeRoot = root
        pdf.Root.MarkInfo = Dictionary(Marked=True)
        pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    pdf.close()


def _write_image(path, page_count, edge):
    pdf = pikepdf.Pdf.new()
    # Deterministic RGB pixels, uncompressed in the file to exercise large inputs.
    pixels = hashlib.shake_256(b'pdfproof-synthetic-image-resource-v1').digest(edge * edge * 3)
    image = pdf.make_stream(pixels)
    image.Type = Name.XObject
    image.Subtype = Name.Image
    image.Width = image.Height = edge
    image.ColorSpace = Name.DeviceRGB
    image.BitsPerComponent = 8
    for _ in range(page_count):
        page = pdf.add_blank_page(page_size=(612, 792))
        page.obj.Resources = Dictionary(XObject=Dictionary(Im=image))
        page.obj.Contents = pdf.make_stream(b'q 500 0 0 500 50 100 cm /Im Do Q')
    pdf.save(path)
    pdf.close()


def _write_ocr_image(path, image_source):
    # Pillow is already a pikepdf runtime dependency; use only the fixed synthetic fixture here.
    from PIL import Image
    with Image.open(image_source) as source:
        image = source.convert('L')
    pdf = pikepdf.Pdf.new()
    page = pdf.add_blank_page(page_size=image.size)
    stream = pdf.make_stream(image.tobytes())
    stream.Type = Name.XObject
    stream.Subtype = Name.Image
    stream.Width, stream.Height = image.size
    stream.ColorSpace = Name.DeviceGray
    stream.BitsPerComponent = 8
    page.obj.Resources = Dictionary(XObject=Dictionary(Im=stream))
    page.obj.Contents = pdf.make_stream(f'q {image.width} 0 0 {image.height} 0 0 cm /Im Do Q'.encode())
    pdf.save(path)
    image.close()
    pdf.close()


def check_report_masking(output, term):
    """Require both generated report formats to omit the supplied raw sentinel."""
    for report_name in ('report.json', 'report.html'):
        if term in (output / report_name).read_text(encoding='utf-8'):
            raise RuntimeError('Synthetic supplied term leaked into report evidence')


def verify_input_hashes(inputs, hashes):
    """Check every generated PDF (including batch copies and malformed controls)."""
    observed = {path.relative_to(inputs).as_posix() for path in inputs.rglob('*.pdf')}
    if observed != set(hashes):
        raise RuntimeError('Generated benchmark PDF inventory changed')
    if any(hashlib.sha256((inputs / name).read_bytes()).hexdigest() != expected
           for name, expected in hashes.items()):
        raise RuntimeError('A generated input changed during inspection')


def generate_workloads(directory, scale=1, image_edge=1400):
    """Return synthetic matrix metadata; no downloaded or customer inputs."""
    directory.mkdir(parents=True, exist_ok=True)
    _write_text(directory / 'small-native.pdf', 1)
    _write_text(directory / 'high-page-count.pdf', 80 * scale)
    _write_text(directory / 'table-heavy.pdf', 4 * scale, 60)
    _write_text(directory / 'tagged-two-column.pdf', 8 * scale, 12, tagged=True)
    _write_image(directory / 'image-heavy.pdf', 3, image_edge)
    return [
        {'name': 'small-native', 'file': 'small-native.pdf', 'pages': 1, 'kind': 'native_text'},
        {'name': 'high-page-count', 'file': 'high-page-count.pdf', 'pages': 80 * scale, 'kind': 'native_text'},
        {'name': 'table-heavy', 'file': 'table-heavy.pdf', 'pages': 4 * scale, 'kind': 'many_text_runs'},
        {'name': 'tagged-two-column', 'file': 'tagged-two-column.pdf', 'pages': 8 * scale, 'kind': 'nested_tagged_columns'},
        {'name': 'image-heavy', 'file': 'image-heavy.pdf', 'pages': 3, 'kind': 'image_content'},
    ]


def _temp_bytes(root):
    total = 0
    try:
        for path in Path(root).rglob('*'):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


def _sample_resources(process, temp_root, stop, peaks):
    import psutil
    while not stop.is_set():
        try:
            root = psutil.Process(process.pid)
            processes = [root, *root.children(recursive=True)]
            peaks['rss'] = max(peaks['rss'], sum(item.memory_info().rss for item in processes
                                                   if item.is_running()))
        except (psutil.Error, OSError):
            pass
        peaks['temp'] = max(peaks['temp'], _temp_bytes(temp_root))
        stop.wait(SAMPLE_SECONDS)
    peaks['temp'] = max(peaks['temp'], _temp_bytes(temp_root))


def run_case(command, environment, temp_root, timeout):
    import psutil
    start = time.perf_counter()
    process_options = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt'
                       else {'start_new_session': True})
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=environment, **process_options)
    stop = threading.Event()
    peaks = {'rss': 0, 'temp': 0}
    sampler = threading.Thread(target=_sample_resources,
                               args=(process, temp_root, stop, peaks), daemon=True)
    sampler.start()
    timed_out = False
    try:
        while process.poll() is None:
            if time.perf_counter() - start > timeout:
                timed_out = True
                if os.name == 'nt':
                    subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=10, check=False)
                else:
                    import signal
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                break
            time.sleep(SAMPLE_SECONDS)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
    finally:
        stop.set()
        sampler.join(timeout=2)
    return {'exit_code': process.returncode, 'timed_out': timed_out,
            'wall_seconds': time.perf_counter() - start,
            'sampled_peak_process_tree_rss_bytes': peaks['rss'],
            'sampled_peak_temporary_bytes': peaks['temp'],
            'resource_sample_interval_seconds': SAMPLE_SECONDS}


def _run_profile(root, file, terms, output, profile, *, timeout, verapdf=None,
                 ocr=None, ocr_data=None, languages='eng', baseline=None, approval=None):
    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(file), '--profile', profile,
               '--timeout', str(timeout), '--out', str(output / 'report.json'),
               '--html', str(output / 'report.html')]
    if profile in ('native-text', 'standard-privacy', 'extended-privacy', 'ocr-assisted', 'combined'):
        command += ['--terms', str(terms)]
    if baseline and approval:
        command += ['--baseline', str(baseline), '--baseline-approval', str(approval)]
    if verapdf and profile == 'combined':
        command += ['--verapdf', str(verapdf)]
    if ocr and profile == 'ocr-assisted':
        command += ['--ocr', str(ocr), '--ocr-languages', languages]
        if ocr_data:
            command += ['--ocr-data', str(ocr_data)]
    return command


def _tool_version(executable, arguments):
    if not executable:
        return 'not_configured'
    try:
        result = subprocess.run([str(executable), *arguments], capture_output=True,
                                text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 'unavailable_or_timed_out'
    line = next((value.strip() for value in (result.stdout + '\n' + result.stderr).splitlines()
                 if value.strip()), 'version_not_reported')
    return line[:180]


def _cpu_name():
    if platform.processor():
        return platform.processor()
    try:
        for line in Path('/proc/cpuinfo').read_text(encoding='utf-8').splitlines():
            if line.startswith('model name'):
                return line.split(':', 1)[1].strip()
    except OSError:
        pass
    return 'not_reported'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=2)
    parser.add_argument('--scale', type=int, default=1, help='multiplier for page and table counts (1–5)')
    parser.add_argument('--image-edge', type=int, default=1400)
    parser.add_argument('--timeout', type=int, default=240)
    parser.add_argument('--verapdf', type=Path)
    parser.add_argument('--ocr', type=Path)
    parser.add_argument('--ocr-data', type=Path)
    parser.add_argument('--ocr-languages', default='eng')
    args = parser.parse_args(argv)
    if not 1 <= args.repeats <= 5 or not 1 <= args.scale <= 5:
        parser.error('--repeats must be 1–5 and --scale must be 1–5')
    if not 256 <= args.image_edge <= 2400 or not 1 <= args.timeout <= 3600:
        parser.error('--image-edge must be 256–2400 and --timeout must be 1–3600 seconds')
    if (args.ocr_data or args.ocr_languages != 'eng') and not args.ocr:
        parser.error('--ocr-data and --ocr-languages require --ocr')
    try:
        import psutil  # noqa: F401
    except ImportError:
        parser.error("install the benchmark extra: python -m pip install '.[benchmark]'")
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='pdfproof-resource-benchmark-') as temporary:
        work = Path(temporary)
        inputs = work / 'inputs'
        workloads = generate_workloads(inputs, args.scale, args.image_edge)
        terms = work / 'terms.txt'
        terms.write_text('NEVER-PRESENT-PRIVATE-CONTROL', encoding='utf-8')
        tagged_baseline = inputs / 'tagged-two-column.pdf'
        tagged_approval = work / 'tagged-approval.json'
        approved = subprocess.run([sys.executable, '-m', 'pdfproof.cli', 'approve-baseline',
                                   str(tagged_baseline), '--out', str(tagged_approval),
                                   '--confirm-approved'], cwd=root, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=args.timeout, check=False)
        if approved.returncode != 0:
            raise RuntimeError('Synthetic tagged-order baseline approval failed')
        hashes = {item['name']: hashlib.sha256((inputs / item['file']).read_bytes()).hexdigest()
                  for item in workloads}
        input_file_hashes = {item['file']: hashes[item['name']] for item in workloads}
        rows = []
        for item in workloads:
            file = inputs / item['file']
            profiles = ('tagged-order',) if item['name'] == 'tagged-two-column' else ('native-text', 'combined')
            for profile in profiles:
                repetitions = []
                for run_index in range(args.repeats):
                    output = work / f'{item["name"]}-{profile}-{run_index}'
                    output.mkdir()
                    with tempfile.TemporaryDirectory(prefix='pdfproof-temp-', dir=work) as tmp:
                        environment = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
                        command = _run_profile(root, file, terms, output, profile,
                                               timeout=args.timeout, verapdf=args.verapdf,
                                               baseline=tagged_baseline if profile == 'tagged-order' else None,
                                               approval=tagged_approval if profile == 'tagged-order' else None)
                        measured = run_case(command, environment, tmp, args.timeout + 15)
                        report_path = output / 'report.json'
                        if measured['timed_out'] or not report_path.is_file():
                            raise RuntimeError('{} / {} did not produce a report (exit={}, timeout={}, entries={})'.format(item['name'], profile, measured['exit_code'], measured['timed_out'], sorted(path.name for path in output.iterdir())))
                        report = json.loads(report_path.read_text(encoding='utf-8'))
                        document = report['documents'][0]
                        check_report_masking(output, 'NEVER-PRESENT-PRIVATE-CONTROL')
                        if document.get('sha256') != hashes[item['name']]:
                            raise RuntimeError('Input fingerprint changed or did not match the benchmark fixture')
                        expected_code = 2 if profile in ('combined', 'tagged-order') or item['kind'] == 'image_content' else 0
                        if measured['exit_code'] != expected_code:
                            raise RuntimeError(f'Unexpected policy exit for {item["name"]}/{profile}')
                        inspection_seconds = document.get('inspection', {}).get('duration_seconds')
                        measured.update(profile=profile, workload=item['name'], pages=item['pages'],
                                        input_bytes=file.stat().st_size,
                                        inspection_seconds=inspection_seconds,
                                        post_inspection_overhead_seconds=(
                                            max(0, measured['wall_seconds'] - inspection_seconds)
                                            if isinstance(inspection_seconds, (int, float)) else None))
                        measured['seconds_per_page'] = round(measured['wall_seconds'] / item['pages'], 6)
                        repetitions.append(measured)
                rows.append({'workload': item['name'], 'kind': item['kind'], 'profile': profile,
                             'runs': repetitions,
                             'summary': {'median_wall_seconds': statistics.median(x['wall_seconds'] for x in repetitions),
                                         'p95_wall_seconds_nearest_rank': percentile95([x['wall_seconds'] for x in repetitions]),
                                         'max_sampled_peak_process_tree_rss_bytes': max(x['sampled_peak_process_tree_rss_bytes'] for x in repetitions),
                                         'max_sampled_peak_temporary_bytes': max(x['sampled_peak_temporary_bytes'] for x in repetitions)}})
        if args.ocr:
            image_path = root / 'tests' / 'fixtures' / 'ocr-english.png'
            if not image_path.is_file():
                raise RuntimeError('OCR workload fixture is unavailable')
            scan = inputs / 'ocr-image-only.pdf'
            _write_ocr_image(scan, image_path)
            file_hash = hashlib.sha256(scan.read_bytes()).hexdigest()
            hashes['ocr-image-only'] = file_hash
            input_file_hashes[scan.name] = file_hash
            ocr_terms = work / 'ocr-terms.txt'
            ocr_terms.write_text('Invoice 7294', encoding='utf-8')
            repetitions = []
            for run_index in range(args.repeats):
                output = work / f'ocr-assisted-{run_index}'
                output.mkdir()
                with tempfile.TemporaryDirectory(prefix='pdfproof-temp-', dir=work) as tmp:
                    environment = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
                    command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(scan),
                               '--profile', 'ocr-assisted', '--terms', str(ocr_terms),
                               '--ocr', str(args.ocr), '--ocr-languages', args.ocr_languages,
                               '--timeout', str(args.timeout), '--out', str(output / 'report.json'),
                               '--html', str(output / 'report.html')]
                    if args.ocr_data:
                        command += ['--ocr-data', str(args.ocr_data)]
                    measured = run_case(command, environment, tmp, args.timeout + 15)
                    report_path = output / 'report.json'
                    if measured['timed_out'] or not report_path.is_file():
                        raise RuntimeError('OCR-assisted workload did not produce a report')
                    report = json.loads(report_path.read_text(encoding='utf-8'))
                    document = report['documents'][0]
                    check_report_masking(output, 'Invoice 7294')
                    if (document.get('sha256') != file_hash or measured['exit_code'] != 2):
                        raise RuntimeError('OCR workload outcome, masking or input fingerprint was unexpected')
                    inspection_seconds = document.get('inspection', {}).get('duration_seconds')
                    measured.update(profile='ocr-assisted', workload='ocr-image-only', pages=1,
                                    input_bytes=scan.stat().st_size,
                                    inspection_seconds=inspection_seconds,
                                    post_inspection_overhead_seconds=(
                                        max(0, measured['wall_seconds'] - inspection_seconds)
                                        if isinstance(inspection_seconds, (int, float)) else None),
                                    ocr_seconds=next((stage['duration_seconds']
                                        for stage in document.get('inspection', {}).get('stages', [])
                                        if stage.get('stage') == 'ocr'), None))
                    repetitions.append(measured)
            rows.append({'workload': 'ocr-image-only', 'kind': 'ocr', 'profile': 'ocr-assisted',
                         'runs': repetitions,
                         'summary': {'median_wall_seconds': statistics.median(x['wall_seconds'] for x in repetitions),
                                     'p95_wall_seconds_nearest_rank': percentile95([x['wall_seconds'] for x in repetitions]),
                                     'max_sampled_peak_process_tree_rss_bytes': max(x['sampled_peak_process_tree_rss_bytes'] for x in repetitions),
                                     'max_sampled_peak_temporary_bytes': max(x['sampled_peak_temporary_bytes'] for x in repetitions)}})
        batch_dir = inputs / 'batch'
        batch_dir.mkdir()
        batch_items = [item for item in workloads if item['name'] in ('small-native', 'tagged-two-column', 'table-heavy')]
        for item in batch_items:
            (batch_dir / item['file']).write_bytes((inputs / item['file']).read_bytes())
        (batch_dir / 'malformed.pdf').write_bytes(b'not a PDF')
        for batch_file in batch_dir.glob('*.pdf'):
            input_file_hashes[batch_file.relative_to(inputs).as_posix()] = hashlib.sha256(batch_file.read_bytes()).hexdigest()
        batch_rows = []
        for run_index in range(args.repeats):
            output = work / f'batch-{run_index}'
            output.mkdir()
            with tempfile.TemporaryDirectory(prefix='pdfproof-temp-', dir=work) as tmp:
                environment = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
                command = [sys.executable, '-m', 'pdfproof.cli', 'check', str(batch_dir),
                           '--profile', 'combined', '--terms', str(terms), '--timeout', str(args.timeout),
                           '--out', str(output / 'report.json'), '--html', str(output / 'report.html')]
                measured = run_case(command, environment, tmp, args.timeout * len(batch_items) + 30)
                report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
                check_report_masking(output, 'NEVER-PRESENT-PRIVATE-CONTROL')
                if (measured['timed_out'] or len(report['documents']) != len(batch_items) + 1 or measured['exit_code'] != 2
                        or not any(doc.get('error') == 'unreadable_or_invalid_pdf'
                                   for doc in report['documents'])):
                    raise RuntimeError('Batch failure isolation or incomplete exit 2 did not hold')
                measured.update(workload='batch-mixed', profile='combined',
                                pages=sum(item['pages'] for item in batch_items),
                                document_count=len(batch_items) + 1,
                                readable_document_count=len(batch_items), malformed_document_count=1)
                measured['seconds_per_page'] = round(measured['wall_seconds'] / measured['pages'], 6)
                batch_rows.append(measured)
        verify_input_hashes(inputs, input_file_hashes)
        unchanged = True
        result = {'schema_version': '1.1',
                  'scope': 'synthetic generated stress workloads only; sampled resources are lower bounds; not customer performance claims',
                  'revision': subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True,
                                             text=True, check=True).stdout.strip(),
                  'source_tree': subprocess.run(['git', 'rev-parse', 'HEAD^{tree}'], cwd=root, capture_output=True, text=True, check=True).stdout.strip(),
                  'dirty_worktree': bool(subprocess.run(['git', 'status', '--porcelain'], cwd=root,
                                                        capture_output=True, text=True, check=True).stdout),
                  'benchmark_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'environment': {'os': platform.system(), 'os_version': platform.release(),
                                  'architecture': platform.machine(), 'cpu': _cpu_name(),
                                  'python': platform.python_version(),
                                  'pikepdf': version('pikepdf'), 'pypdfium2': version('pypdfium2'),
                                  'psutil': version('psutil'), 'pillow': version('Pillow')},
                  'external_tools': {
                      'verapdf': _tool_version(args.verapdf, ['--version']),
                      'tesseract': _tool_version(args.ocr, ['--version']),
                      'ocr_model_sha256': {
                          language: hashlib.sha256((args.ocr_data / f'{language}.traineddata').read_bytes()).hexdigest()
                          for language in args.ocr_languages.split('+')
                          if args.ocr and args.ocr_data and (args.ocr_data / f'{language}.traineddata').is_file()
                      }},
                  'parameters': {'repeats': args.repeats, 'scale': args.scale,
                                 'image_edge': args.image_edge, 'timeout_seconds_per_document': args.timeout,
                                 'resource_sample_interval_seconds': SAMPLE_SECONDS,
                                 'ocr_configured': bool(args.ocr)},
                  'input_sha256': hashes, 'input_file_sha256': input_file_hashes,
                  'unchanged_inputs': unchanged, 'both_report_formats_masked': True,
                  'measurements': rows, 'batch': {'documents': [item['name'] for item in batch_items],
                                                  'runs': batch_rows},
                  'limitations': ['Synthetic data is not representative of customer PDFs.',
                                  'Sampled RSS and temporary size are lower bounds and can miss brief peaks.',
                                  'Wall time includes subprocess launch, Python startup, parsing, inspection, validator/OCR where enabled, and report writes.',
                                  'Post-inspection overhead is a residual (startup, policy and report work combined), not an isolated report-render timing.',
                                  'Stage times are reported only where the product measures them.',
                                  'No concurrency throughput or customer service target is inferred.',
                                  'OCR workload runs only when explicitly configured with local Tesseract.']}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print('Synthetic resource benchmark passed; aggregate results saved.')


if __name__ == '__main__':
    main()
