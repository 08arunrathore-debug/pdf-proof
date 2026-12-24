"""Explicit network setup for hash-pinned Apache-2.0 tessdata_best models.

Never called during a PDF scan. Existing model files are verified, not overwritten.
"""
import argparse
import hashlib
import json
import math
import ssl
import tempfile
import time
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.client import IncompleteRead
from pathlib import Path
from urllib.error import HTTPError, URLError
import urllib.request

RETRYABLE_HTTP_CODES = {408, 429, 500, 502, 503, 504}
DOWNLOAD_ATTEMPTS = 5
DOWNLOAD_TIMEOUT_SECONDS = 60
RETRY_WAIT_BUDGET_SECONDS = 60
RATE_LIMIT_WITHOUT_GUIDANCE_SECONDS = 60


def retry_delay(error, attempt):
    """Honor provider guidance; never cap a requested wait downwards."""
    backoff = 2 ** attempt
    if not isinstance(error, HTTPError):
        return backoff
    guidance = error.headers.get('Retry-After') if error.headers else None
    if guidance is None:
        # One conservative wait fits the total budget; further unhinted 429s defer.
        return RATE_LIMIT_WITHOUT_GUIDANCE_SECONDS if error.code == 429 else backoff
    try:
        raw = guidance.strip()
        if raw.isascii() and raw.isdecimal():
            delay = int(raw)
        else:
            when = parsedate_to_datetime(raw)
            if when.tzinfo is None:
                # HTTP-date's obsolete asctime format is also UTC.
                when = when.replace(tzinfo=timezone.utc)
            delay = max(0, math.ceil(when.timestamp() - time.time()))
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        raise OSError('Model provider supplied invalid Retry-After guidance; retry setup later.') from error
    # A zero/past valid hint permits a retry, but normal backoff avoids a burst.
    return max(backoff, delay)


def download_model(model):
    """Retry only transient transport/rate-limit failures; never retry integrity errors."""
    last_error = None
    remaining_wait = RETRY_WAIT_BUDGET_SECONDS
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
        delay = retry_delay(last_error, attempt)
        if delay > remaining_wait:
            raise OSError(
                f'Model download retry deferred: required wait {delay}s exceeds '
                f'the remaining {remaining_wait}s retry wait budget. Retry setup later.'
            ) from last_error
        time.sleep(delay)
        remaining_wait -= delay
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
