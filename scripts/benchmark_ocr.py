"""Measure OCR-only recognition on two labelled synthetic images, not customers."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess


def distance(a, b):
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def normalized(value):
    return re.sub(r'\s+', ' ', value).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ocr', required=True, type=Path)
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    rows = []
    for name, language in [('english', 'eng'), ('hindi', 'hin')]:
        image = root / 'tests/fixtures' / ('ocr-' + name + '.png')
        truth = json.loads(image.with_suffix('.json').read_text(encoding='utf-8'))
        if hashlib.sha256(image.read_bytes()).hexdigest() != truth['image_sha256']:
            raise ValueError('Fixture hash mismatch')
        model = args.data / (language + '.traineddata')
        result = subprocess.run([str(args.ocr.resolve()), str(image), 'stdout', '--oem', '1',
                                 '-l', language, '--tessdata-dir', str(args.data.resolve())],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=True)
        text = normalized(result.stdout.decode('utf-8'))
        expected = normalized(' '.join(truth['text']))
        errors = distance(expected, text)
        rows.append({'language': language, 'fixture_sha256': truth['image_sha256'],
                     'model_sha256': hashlib.sha256(model.read_bytes()).hexdigest(),
                     'reference_characters': len(expected), 'character_edits': errors,
                     'character_error_rate': errors / len(expected),
                     'expected_phrase_occurrences': len(truth['text']),
                     'observed_phrase_occurrences': sum(text.count(phrase) for phrase in truth['text']),
                     'negative_controls': 1, 'negative_control_detections': int('ABSENT-CANARY-7395' in text)})
    summary = {'scope': 'Two synthetic images only; not real-world OCR precision, recall or a safety certificate.',
               'normalization': 'collapse whitespace; preserve case and punctuation', 'results': rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
