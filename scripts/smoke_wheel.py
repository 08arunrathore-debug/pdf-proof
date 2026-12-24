"""Install the built wheel in a fresh environment and exercise its CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parent.parent
wheels = list((root / 'dist').glob('*.whl'))
if len(wheels) != 1:
    raise SystemExit('Expected exactly one wheel in dist/')
# Setuptools can retain removed modules in build/ after switching branches.
# Refuse a wheel containing stale package files before installing it.
with zipfile.ZipFile(wheels[0]) as archive:
    for name in archive.namelist():
        if name.startswith(('pdfproof/', 'spike/')) and not name.endswith('/'):
            source = root / name
            if not source.is_file() or source.read_bytes() != archive.read(name):
                raise SystemExit('Wheel contains stale or mismatched package files; clean build/ and rebuild')

with tempfile.TemporaryDirectory(prefix='pdfproof-wheel-') as temporary:
    work = Path(temporary)
    env = work / 'env'
    subprocess.run([sys.executable, '-m', 'venv', str(env)], check=True)
    python = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    subprocess.run([str(python), '-m', 'pip', 'install', str(wheels[0])], check=True, cwd=work)
    subprocess.run([str(python), '-m', 'spike.fixtures'], check=True, cwd=work)
    report = work / 'report.json'
    html = work / 'report.html'
    command = env / ('Scripts/pdfproof.exe' if os.name == 'nt' else 'bin/pdfproof')
    doctor = subprocess.run([str(command), 'doctor', '--json'], cwd=work,
                            capture_output=True, text=True, check=False)
    if doctor.returncode != 0:
        raise SystemExit('Installed doctor did not recognize the clean core environment')
    doctor_report = json.loads(doctor.stdout)
    if (doctor_report.get('schema_version') != '1.0' or doctor_report.get('status') != 'ready'
            or {item['name'] for item in doctor_report['core']} != {'pikepdf', 'pypdfium2'}):
        raise SystemExit('Installed doctor returned an unexpected core dependency report')
    result = subprocess.run([str(command), 'check', str(work / 'fixtures' / 'approved.pdf'),
                             '--checks', 'privacy', '--out', str(report), '--html', str(html)], cwd=work)
    if result.returncode != 2:
        raise SystemExit(f'Expected incomplete-coverage exit 2, got {result.returncode}')
    data = json.loads(report.read_text(encoding='utf-8'))
    if data['documents'][0]['coverage']['privacy']['status'] != 'partial' or not html.exists():
        raise SystemExit('Installed-wheel report did not contain expected coverage')
    terms = work / 'terms.txt'
    terms.write_text('SYNTHETIC-ID-4826', encoding='utf-8')
    for filename, expected in [('approved.pdf', 0), ('defective.pdf', 1)]:
        result = subprocess.run([str(command), 'check', str(work / 'fixtures' / filename),
                                 '--checks', 'privacy', '--scope', 'native-text', '--terms', str(terms),
                                 '--out', str(report), '--html', str(html)], cwd=work, capture_output=True)
        if result.returncode != expected:
            raise SystemExit(f'Native-text {filename}: expected exit {expected}, got {result.returncode}')
        data = json.loads(report.read_text(encoding='utf-8'))
        if filename == 'approved.pdf':
            # Compare the published reference after replacing only environment-
            # dependent identity fields. Coverage, policy and findings must agree.
            from html import escape
            reference = json.loads((root / 'docs' / 'sample-native-text.json').read_text(encoding='utf-8'))
            actual = data['documents'][0]
            expected_document = reference['documents'][0]
            actual_html = html.read_text(encoding='utf-8')
            for field in ('file', 'sha256'):
                actual_html = actual_html.replace(escape(actual[field], quote=True),
                                                  escape(expected_document[field], quote=True))
                actual[field] = expected_document[field]
            if data != reference:
                raise SystemExit('Installed JSON differs from the published scoped reference')
            if actual_html != (root / 'docs' / 'sample-native-text.html').read_text(encoding='utf-8'):
                raise SystemExit('Installed HTML differs from the published scoped reference')
        if data['documents'][0]['coverage']['privacy']['scope'] != 'known_terms_in_native_page_text':
            raise SystemExit('Installed-wheel report omitted the declared scope')
        if 'SYNTHETIC-ID-4826' in report.read_text(encoding='utf-8') or 'SYNTHETIC-ID-4826' in html.read_text(encoding='utf-8'):
            raise SystemExit('Installed-wheel report leaked a supplied term')

    # This synthetic baseline is approved only for this automated test. Actual
    # publisher baselines require a human to review the intended sequence.
    approval = work / 'approved.json'
    baseline = work / 'fixtures' / 'approved.pdf'
    subprocess.run([str(command), 'approve-baseline', str(baseline), '--out', str(approval),
                    '--confirm-approved'], cwd=work, check=True)
    for filename, changed in [('approved.pdf', False), ('order-swapped.pdf', True),
                              ('corrected.pdf', False)]:
        result = subprocess.run([str(command), 'check', str(work / 'fixtures' / filename),
                                 '--checks', 'accessibility', '--baseline', str(baseline),
                                 '--baseline-approval', str(approval),
                                 '--out', str(report), '--html', str(html)], cwd=work, capture_output=True)
        data = json.loads(report.read_text(encoding='utf-8'))
        document = data['documents'][0]
        findings = [f for f in document['findings'] if f['rule_id'] == 'A11Y-ORDER-001']
        if (result.returncode != 2 or document['reading_order']['status'] != 'compared'
                or document['reading_order']['approval'] != 'verified' or bool(findings) != changed
                or document['coverage']['privacy']['reason'] != 'not_requested'):
            raise SystemExit('Installed accessibility demo produced an unexpected outcome')
        if changed and (findings[0]['classification'] != 'order_changed'
                        or not all(ref['page'] == 1 and ref['mcid'] in (0, 1)
                                   for change in findings[0]['changes']
                                   for ref in change['before'] + change['after'])
                        or 'order_changed' not in html.read_text(encoding='utf-8')):
            raise SystemExit('Installed accessibility report omitted localized order changes')
        evidence = report.read_text(encoding='utf-8') + html.read_text(encoding='utf-8')
        if any(text in evidence for text in ('First paragraph', 'Second paragraph')):
            raise SystemExit('Installed accessibility report disclosed block content')


    for filename, defective in [('defective.pdf', True), ('corrected.pdf', False)]:
        result = subprocess.run([str(command), 'check', str(work / 'fixtures' / filename),
                                 '--checks', 'privacy,accessibility', '--terms', str(terms),
                                 '--baseline', str(baseline), '--baseline-approval', str(approval),
                                 '--out', str(report), '--html', str(html)], cwd=work, capture_output=True)
        document = json.loads(report.read_text(encoding='utf-8'))['documents'][0]
        confirmed = any(f['result_type'] == 'confirmed_match' for f in document['findings'])
        order_changed = any(f['rule_id'] == 'A11Y-ORDER-001' for f in document['findings'])
        if result.returncode != 2 or confirmed != defective or order_changed != defective:
            raise SystemExit('Installed combined demo failed to distinguish defective and corrected exports')
        if 'SYNTHETIC-ID-4826' in report.read_text(encoding='utf-8') + html.read_text(encoding='utf-8'):
            raise SystemExit('Installed combined demo disclosed a supplied term')


    # Verify packaged UI assets and real HTTP -> CLI reports outside the checkout.
    import base64
    import time
    from urllib.request import Request, urlopen
    web = subprocess.Popen([str(python), '-m', 'pdfproof.web'], cwd=work,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        url = web.stdout.readline().strip().removeprefix('PDF Proof: ')
        if not url.startswith('http://127.0.0.1:'):
            raise SystemExit('Installed web interface did not start')
        origin = url.rstrip('/')
        if b'Check your documents' not in urlopen(origin, timeout=10).read():
            raise SystemExit('Installed wheel omitted UI assets')
        session = json.load(urlopen(origin + '/api/session', timeout=10))
        if set(session['profiles']) != {'native-text', 'standard-privacy', 'extended-privacy',
                                       'ocr-assisted', 'pdfua-machine', 'tagged-order', 'combined'}:
            raise SystemExit('Installed UI omitted a declared inspection profile')
        payload = json.dumps({'pdf': base64.b64encode((work / 'fixtures' / 'defective.pdf').read_bytes()).decode(),
                              'profile': 'native-text', 'terms': 'SYNTHETIC-ID-4826'}).encode()
        request = Request(origin + '/api/check', payload, headers={'Content-Type': 'application/json',
                          'Origin': origin, 'X-PDFProof-Token': session['token']})
        summary = json.load(urlopen(request, timeout=110))
        if summary['exit_code'] != 1:
            raise SystemExit('Installed web check did not find the seeded leak')
        for field in ('html', 'json'):
            if b'SYNTHETIC-ID-4826' in urlopen(origin + summary[field], timeout=10).read():
                raise SystemExit('Installed web report disclosed a term')
        request = Request(origin + '/api/jobs', payload, headers={'Content-Type': 'application/json',
                          'Origin': origin, 'X-PDFProof-Token': session['token']})
        submitted = json.load(urlopen(request, timeout=10))
        deadline = time.monotonic() + 30
        while True:
            job = json.load(urlopen(origin + '/api/jobs/' + submitted['id'], timeout=10))
            if job['state'] == 'completed':
                break
            if job['state'] == 'failed' or time.monotonic() >= deadline:
                raise SystemExit(f'Installed asynchronous UI check failed: {job.get("error", job["state"])}')
            time.sleep(.05)
        if job['result']['exit_code'] != 1 or job['result']['profile'] != 'native-text':
            raise SystemExit('Installed asynchronous profile check returned an unexpected result')
        for field in ('html', 'json'):
            if b'SYNTHETIC-ID-4826' in urlopen(origin + job['result'][field], timeout=10).read():
                raise SystemExit('Installed asynchronous report disclosed a supplied term')
    finally:
        web.terminate()
        web.communicate(timeout=15)

print("Fresh wheel installation and privacy and accessibility CLI checks passed")
