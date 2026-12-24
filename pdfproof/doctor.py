"""Local installation diagnostics; no network requests or document access."""
import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

LANGUAGE_PATTERN = re.compile(r'[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*\Z')
MINIMUM_PYTHON = (3, 11)
VERAPDF_VERSION = '1.30.4'


def _resolve(executable):
    if executable is None:
        return None
    value = str(executable)
    found = shutil.which(value)
    if found:
        return found
    path = Path(value)
    if path.is_file() and (os.name == 'nt' or os.access(path, os.X_OK)):
        return str(path)
    return None


def _first_version_line(output, product):
    # Retain only a recognized product/version token. Tool output can contain
    # installation paths, environment variables or other user-local details.
    match = re.search(r'\b' + re.escape(product) + r'\s+(?:version\s*)?v?([0-9]+(?:\.[0-9]+)+[0-9A-Za-z._+-]*)', output, re.IGNORECASE)
    if match is None:
        return None
    return f'{product} {match.group(1)}'


def _probe_tool(name, executable, timeout, expected=None, major_at_least=None):
    if executable is None:
        return {'name': name, 'status': 'not_configured', 'version': None,
                'guidance': 'Optional integration is not configured.'}
    resolved = _resolve(executable)
    if resolved is None:
        return {'name': name, 'status': 'unavailable', 'version': None,
                'guidance': 'Check the local executable path and its permissions.'}
    try:
        result = subprocess.run([resolved, '--version'], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                errors='replace', timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {'name': name, 'status': 'timeout', 'version': None,
                'guidance': 'The local version check timed out; verify the installation.'}
    except OSError:
        return {'name': name, 'status': 'unavailable', 'version': None,
                'guidance': 'Check the local executable path and its permissions.'}
    version = _first_version_line(result.stdout or '', name)
    if result.returncode != 0 or version is None:
        return {'name': name, 'status': 'version_check_failed', 'version': None,
                'guidance': 'Run the tool locally with --version and inspect its installation.'}
    if expected is not None and version != f'{name} {expected}':
        return {'name': name, 'status': 'version_mismatch', 'version': version,
                'expected': expected, 'guidance': 'Install the pinned veraPDF version 1.30.4.'}
    if major_at_least is not None:
        match = re.search(r'(?i)\btesseract\s+(\d+)(?:\.\d+)*', version)
        if match is None or int(match.group(1)) < major_at_least:
            return {'name': name, 'status': 'version_mismatch', 'version': version,
                    'expected': f'Tesseract {major_at_least}.x or newer',
                    'guidance': 'Install Tesseract 5 or newer.'}
    return {'name': name, 'status': 'available', 'version': version,
            'guidance': 'Available locally.'}


def _model_present(path):
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def inspect(*, verapdf=None, ocr=None, ocr_data=None, ocr_languages='eng', timeout=10):
    if not LANGUAGE_PATTERN.fullmatch(ocr_languages):
        raise ValueError('OCR languages must be plus-separated language identifiers.')
    if not 1 <= timeout <= 60:
        raise ValueError('Diagnostic timeout must be between 1 and 60 seconds.')
    python_ok = sys.version_info[:2] >= MINIMUM_PYTHON
    result = {
        'schema_version': '1.0',
        'python': {'version': '.'.join(map(str, sys.version_info[:3])),
                   'minimum': '3.11', 'status': 'available' if python_ok else 'unsupported'},
        'core': [], 'optional': [],
    }
    core_ok = python_ok
    for package in ('pikepdf', 'pypdfium2'):
        try:
            package_version = importlib.metadata.version(package)
            item = {'name': package, 'status': 'available', 'version': package_version}
        except importlib.metadata.PackageNotFoundError:
            item = {'name': package, 'status': 'unavailable', 'version': None,
                    'guidance': 'Reinstall PDF Proof in its Python environment.'}
            core_ok = False
        result['core'].append(item)
    validator = _probe_tool('veraPDF', verapdf, timeout, expected=VERAPDF_VERSION)
    ocr_tool = _probe_tool('Tesseract', ocr, timeout, major_at_least=5)
    result['optional'].append(validator)
    result['optional'].append(ocr_tool)
    if ocr_data is not None:
        data_dir = Path(ocr_data)
        if data_dir.is_dir():
            available = [lang for lang in dict.fromkeys(ocr_languages.split('+'))
                         if _model_present(data_dir / (lang + '.traineddata'))]
            missing = [lang for lang in dict.fromkeys(ocr_languages.split('+')) if lang not in available]
            status = 'available' if not missing else 'incomplete'
        else:
            available, missing, status = [], list(dict.fromkeys(ocr_languages.split('+'))), 'unavailable'
        result['optional'].append({'name': 'OCR language data', 'status': status,
                                   'languages_available': available, 'languages_missing': missing,
                                   'guidance': 'Provision the pinned local tessdata_best files for each missing language.'
                                   if missing else 'Requested local language files are present and nonempty; OCR inference is not tested.'})
    elif ocr is not None:
        result['optional'].append({'name': 'OCR language data', 'status': 'not_checked',
                                   'languages': list(dict.fromkeys(ocr_languages.split('+'))),
                                   'guidance': 'Pass --ocr-data to verify local model files.'})
    requested_failures = any(item['status'] in ('unavailable', 'timeout', 'version_check_failed',
                                                 'version_mismatch', 'incomplete')
                             for item in result['optional'])
    result['status'] = 'ready' if core_ok and not requested_failures else 'attention'
    return result


def exit_code(result):
    return 0 if result['status'] == 'ready' else 1


def format_text(result):
    lines = [f"PDF Proof diagnostics: {result['status']}",
             f"Python {result['python']['version']} (minimum {result['python']['minimum']}): {result['python']['status']}"]
    for item in result['core'] + result['optional']:
        version = f" · {item['version']}" if item.get('version') else ''
        lines.append(f"{item['name']}: {item['status']}{version}")
        if item.get('guidance') and item['status'] not in ('available', 'not_configured', 'not_checked'):
            lines.append(f"  {item['guidance']}")
    return '\n'.join(lines) + '\n'
