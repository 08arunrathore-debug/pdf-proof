"""Constrained reading-order comparison using the experimental tag resolver."""
from difflib import SequenceMatcher
from collections import Counter
from pathlib import Path
import pikepdf

from spike.inspect import tagged_sequence


def block_reference(block):
    reference = {'page': block['page'], 'mcid': block['mcid']}
    if block.get('widget') is not None:
        reference['widget'] = block['widget']
    if block.get('annotation') is not None:
        reference['annotation'] = block['annotation']
    if block.get('stream') is not None:
        reference['stream'] = block['stream']
    return reference


def compare_order(candidate, baseline, *, max_bytes, max_pages):
    baseline = Path(baseline)
    if baseline.stat().st_size > max_bytes:
        raise ValueError('baseline size limit')
    with pikepdf.open(baseline) as pdf:
        if len(pdf.pages) > max_pages:
            raise ValueError('baseline page limit')
    before = tagged_sequence(baseline)
    after = before if Path(candidate).resolve() == baseline.resolve() else tagged_sequence(Path(candidate))
    if not before or not after or len(before) > 10000 or len(after) > 10000:
        raise ValueError('empty or oversized reading order')
    # Only repeated content needs reference-assisted alignment. Unrelated
    # unique blocks may still be edited, added, removed, or renumbered.
    before_keys = [(x['kind'], x['text']) for x in before]
    after_keys = [(x['kind'], x['text']) for x in after]
    duplicates = len(set(before_keys)) != len(before_keys) or len(set(after_keys)) != len(after_keys)
    if duplicates:
        before_counts, after_counts = Counter(before_keys), Counter(after_keys)
        repeated = {key for key in before_counts.keys() | after_counts.keys()
                    if before_counts[key] > 1 or after_counts[key] > 1}

        def align(blocks):
            return [(block['kind'], block['text'], block['page'], block['mcid'],
                     tuple(block['stream']) if block.get('stream') else tuple(block['widget']) if block.get('widget')
                     else tuple(block['annotation']) if block.get('annotation') else None)
                    if (block['kind'], block['text']) in repeated
                    else (block['kind'], block['text']) for block in blocks]

        before_keys, after_keys = align(before), align(after)
        before_refs = [key for key in before_keys if len(key) == 5]
        after_refs = [key for key in after_keys if len(key) == 5]
        if (len(set(before_refs)) != len(before_refs) or len(set(after_refs)) != len(after_refs)
                or Counter(before_refs) != Counter(after_refs)):
            raise ValueError('ambiguous duplicate blocks')
    matcher = SequenceMatcher(a=before_keys, b=after_keys, autojunk=False)
    changes = []
    before_content = Counter((x['kind'], x['text']) for x in before)
    after_content = Counter((x['kind'], x['text']) for x in after)
    order_only = before_content == after_content
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        removed = [(x['kind'], x['text']) for x in before[a0:a1]]
        inserted = [(x['kind'], x['text']) for x in after[b0:b1]]
        if order_only:
            explanation = 'reordered_content'
        elif tag == 'insert' and all(key not in before_content for key in inserted):
            explanation = 'inserted_content'
        elif tag == 'delete' and all(key not in after_content for key in removed):
            explanation = 'removed_content'
        elif (tag == 'replace' and all(key not in after_content for key in removed)
              and all(key not in before_content for key in inserted)):
            explanation = 'replaced_content'
        else:
            explanation = 'ambiguous_content_or_order_change'
        changes.append({'change': tag, 'explanation': explanation,
                        'explanation_version': 'sequence-diff-v1',
                        'before': [block_reference(x) for x in before[a0:a1]],
                        'after': [block_reference(x) for x in after[b0:b1]]})
    classification = ('unchanged' if not changes else
                      'order_changed' if Counter((x['kind'], x['text']) for x in before) == Counter((x['kind'], x['text']) for x in after)
                      else 'content_or_order_changed')
    return (changes, [block_reference(item) for item in after], classification,
            'page_mcid_assisted' if duplicates else 'unique_content')
