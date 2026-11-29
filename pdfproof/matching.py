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


def normalized_with_spans(text, *, max_characters=1000000, max_cluster=128):
    """Map NFKC/casefold text to conservative source spans in linear-sized work.

    Base characters and their following Unicode marks are normalized together.
    Normalizing across other boundaries (for example Hangul Jamo) may differ;
    the whole-text comparison rejects such cases instead of guessing offsets.
    """
    if len(text) > max_characters:
        return None
    out = []
    spans = []
    pending_space = None
    index = 0
    while index < len(text):
        start = index
        index += 1
        while index < len(text) and unicodedata.category(text[index]).startswith('M'):
            index += 1
            if index - start > max_cluster:
                return None
        chunk = unicodedata.normalize('NFKC', text[start:index]).casefold()
        for char in chunk:
            if char.isspace():
                if out:
                    pending_space = (pending_space[0] if pending_space else start, index)
            else:
                if pending_space is not None:
                    out.append(' ')
                    spans.append(pending_space)
                    pending_space = None
                out.append(char)
                spans.append((start, index))
    normalized = ''.join(out)
    if normalized != normalize(text):
        return None
    return normalized, spans
