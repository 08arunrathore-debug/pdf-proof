"""Constrained reading-order comparison using the experimental tag resolver."""
from difflib import SequenceMatcher
from collections import Counter
from pathlib import Path
import pikepdf

from spike.inspect import tagged_sequence


def compare_order(candidate, baseline, *, max_bytes, max_pages):
    baseline = Path(baseline)
    if baseline.stat().st_size > max_bytes:
        raise ValueError('baseline size limit')
    with pikepdf.open(baseline) as pdf:
        if len(pdf.pages) > max_pages:
            raise ValueError('baseline page limit')
    before = tagged_sequence(baseline)
    after = tagged_sequence(Path(candidate))
    if not before or not after or len(before) > 10000 or len(after) > 10000:
        raise ValueError('empty or oversized reading order')
    # Duplicate anchors make text-only alignment ambiguous, even when sequences match.
    if len({(x['kind'], x['text']) for x in before}) != len(before) or len({(x['kind'], x['text']) for x in after}) != len(after):
        raise ValueError('ambiguous duplicate blocks')
    # Text is used only in memory to align blocks; never include it in output.
    matcher = SequenceMatcher(a=[(x['kind'], x['text']) for x in before], b=[(x['kind'], x['text']) for x in after], autojunk=False)
    changes = []
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        changes.append({'change': tag,
                        'before': [{'page': x['page'], 'mcid': x['mcid']} for x in before[a0:a1]],
                        'after': [{'page': x['page'], 'mcid': x['mcid']} for x in after[b0:b1]]})
    classification = ('unchanged' if not changes else
                      'order_changed' if Counter((x['kind'], x['text']) for x in before) == Counter((x['kind'], x['text']) for x in after)
                      else 'content_or_order_changed')
    return changes, [{'page': item['page'], 'mcid': item['mcid']} for item in after], classification
