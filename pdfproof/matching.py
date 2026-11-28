"""Documented exact and normalized matching for privacy terms."""
import unicodedata


def normalize(text):
    """Apply Unicode NFKC, case folding, and collapse Unicode whitespace."""
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def counts(text, terms, mode):
    if mode == 'normalized':
        text = normalize(text)
        terms = [normalize(term) for term in terms]
    return [text.count(term) if term else 0 for term in terms]


def normalized_with_spans(text, *, max_characters=4096):
    """Normalize with conservative source ranges, or return None for large inputs.

    Prefix normalization handles combining sequences and case-fold expansions without
    assuming one input character maps to one normalized character. The explicit cap
    bounds the quadratic prefix work. Whitespace and changed spans may be overinclusive.
    """
    if len(text) > max_characters:
        return None
    previous = ''
    spans = []
    for i in range(len(text)):
        current = normalize(text[:i + 1])
        common = 0
        while common < min(len(previous), len(current)) and previous[common] == current[common]:
            common += 1
        if common < len(spans):
            start = spans[common][0]
        elif spans:
            start = spans[-1][1]
        else:
            start = 0
        spans = spans[:common] + [(start, i + 1)] * (len(current) - common)
        previous = current
    return previous, spans
