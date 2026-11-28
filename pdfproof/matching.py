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
