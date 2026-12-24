"""Explicit network setup for hash-pinned Apache-2.0 tessdata_best models.

Never called during a PDF scan. Existing model files are verified, not overwritten.
"""
import argparse
import hashlib
import json
import ssl
import tempfile
import time
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
import urllib.request

RETRYABLE_HTTP_CODES = {408, 429, 500, 502, 503, 504}
DOWNLOAD_ATTEMPTS = 5
DOWNLOAD_TIMEOUT_SECONDS = 60


def download_model(model):
    """Retry only transient transport/rate-limit failures; never retry integrity errors."""
    last_error = None
    for attempt in range(DOWNLOAD_ATTEMPTS):
        try:
            with urllib.request.urlopen(model['url'], timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
                data = response.read(model['bytes'] + 1)
        except HTTPError as error:
            if error.code not in RETRYABLE_HTTP_CODES:
                raise
            last_error = error
        except (URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
            if isinstance(getattr(error, 'reason', None), ssl.SSLCertVerificationError):
                raise
            last_error = error
        else:
            if len(data) != model['bytes'] or hashlib.sha256(data).hexdigest() != model['sha256']:
                raise ValueError('Downloaded model failed integrity verification.')
            return data
        if attempt + 1 == DOWNLOAD_ATTEMPTS:
            raise OSError(f'Unable to download the pinned model after {DOWNLOAD_ATTEMPTS} attempts.') from last_error
        retry_after = (last_error.headers.get('Retry-After')
                       if isinstance(last_error, HTTPError) and last_error.headers else None)
        try:
            delay = min(60, max(0, int(retry_after))) if retry_after else 2 ** attempt
        except (TypeError, ValueError):
            delay = 2 ** attempt
        time.sleep(delay)
    raise OSError('Unable to download the pinned model.') from last_error


def provision(model, destination):
    target = destination / (model['language'] + '.traineddata')
    if target.exists():
        data = target.read_bytes()
        if hashlib.sha256(data).hexdigest() != model['sha256']:
            raise ValueError('Existing model hash differs; choose a new model directory.')
        return
    data = download_model(model)
    with tempfile.NamedTemporaryFile(dir=destination, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        # Exclusive creation prevents a concurrent setup from replacing a model.
        with target.open('xb') as stream:
            stream.write(temporary.read_bytes())
    finally:
        temporary.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--languages', default='eng', help='pinned languages, e.g. eng+hin')
    args = parser.parse_args()
    lock = json.loads((Path(__file__).resolve().parents[1] / 'tests/corpus/ocr-models.json').read_text())
    models = {m['language']: m for m in lock['models']}
    languages = list(dict.fromkeys(args.languages.split('+')))
    if not languages or any(lang not in models for lang in languages):
        parser.error('Choose languages from the pinned model lock: ' + ', '.join(models))
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        for lang in languages:
            provision(models[lang], args.out)
    except (OSError, ValueError) as error:
        parser.exit(2, str(error) + '\n')
    print('Verified local tessdata_best models: ' + '+'.join(languages))


if __name__ == '__main__':
    main()
