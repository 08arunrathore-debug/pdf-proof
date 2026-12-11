"""Source-bound diagnosis of one veraPDF table-fixture rule discrepancy.

Only temporary copies are changed. This does not remap upstream findings or
resolve which rule the corpus maintainers intend the original fixture to test.
"""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import pikepdf
from pdfproof.verapdf import VERSION, validate

FIXTURE_SHA256 = 'f2080431e5e620790cf3a4c0fcbd3c578e2df515aa217c89b16d6eb5f91b4c54'
TABLE_RULES = {'veraPDF:7.2:41', 'veraPDF:7.2:42', 'veraPDF:7.2:43'}
EXPECTED = {
    'original': ['veraPDF:7.2:42'],
    'first_cell_span_one': [],
    'second_cell_span_five': ['veraPDF:7.2:41'],
}


def table_cells(pdf):
    """Resolve the exact pinned shape, rejecting changed fixture structure."""
    document = pdf.Root.StructTreeRoot.K[0]
    tables = [child for child in document.K if child.get('/S') == pikepdf.Name.Table]
    if len(tables) != 1:
        raise ValueError('Unexpected fixture table structure')
    rows = tables[0].K
    if len(rows) != 3 or any(row.get('/S') != pikepdf.Name.TR or len(row.K) != 4 for row in rows):
        raise ValueError('Unexpected fixture table structure')
    return rows[0].K


def set_span(cell, span):
    attributes = cell.get('/A')
    if not isinstance(attributes, pikepdf.Array):
        raise ValueError('Unexpected fixture attributes')
    table = [a for a in attributes if isinstance(a, pikepdf.Dictionary) and a.get('/O') == pikepdf.Name.Table]
    if len(table) != 1:
        raise ValueError('Unexpected fixture attributes')
    table[0].RowSpan = span


def diagnose(source, executable):
    source = Path(source).resolve()
    if hashlib.sha256(source.read_bytes()).hexdigest() != FIXTURE_SHA256:
        raise ValueError('Unexpected fixture fingerprint')
    results = []
    with tempfile.TemporaryDirectory(prefix='pdfproof-rowspan-') as temporary:
        for case, expected in EXPECTED.items():
            candidate = source
            if case != 'original':
                candidate = Path(temporary) / (case + '.pdf')
                with pikepdf.open(source) as pdf:
                    cells = table_cells(pdf)
                    set_span(cells[0], 1)
                    if case == 'second_cell_span_five':
                        set_span(cells[1], 5)
                    pdf.save(candidate)
            stage, findings = validate(executable, candidate, 40)
            actual = sorted(f['rule_id'] for f in findings if f['rule_id'] in TABLE_RULES)
            results.append({'case': case, 'validator': stage,
                            'expected_table_rules': expected, 'actual_table_rules': actual,
                            'all_failed_rules': sorted(f['rule_id'] for f in findings),
                            'agrees': stage['status'] == 'completed' and actual == expected})
    unchanged = hashlib.sha256(source.read_bytes()).hexdigest() == FIXTURE_SHA256
    original = results[0]
    filename_agrees = ('veraPDF:7.2:41' in original['actual_table_rules']
                       if original['validator']['status'] == 'completed' else None)
    return {'validator_version': VERSION, 'fixture_sha256': FIXTURE_SHA256,
            'source_unchanged': unchanged, 'results': results,
            'diagnostic_controls_passed': unchanged and all(r['agrees'] for r in results),
            'original_filename_rule_agrees': filename_agrees,
            'scope': 'Controlled rule-path diagnosis, not upstream approval of the filename expectation.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path)
    parser.add_argument('--validator', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if (args.fixture.resolve() == args.out.resolve() or args.validator.resolve() == args.out.resolve()
            or (args.out.exists() and (args.out.samefile(args.fixture) or args.out.samefile(args.validator)))):
        parser.error('Output must not overwrite a fixture or executable')
    result = diagnose(args.fixture, args.validator)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'diagnostic_controls_passed': result['diagnostic_controls_passed'],
                      'original_filename_rule_agrees': result['original_filename_rule_agrees']}))
    return int(not result['diagnostic_controls_passed'])


if __name__ == '__main__':
    raise SystemExit(main())
