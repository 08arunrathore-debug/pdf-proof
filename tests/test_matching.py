from pdfproof.matching import normalized_with_spans


def test_normalized_spans_cover_expansion_combining_and_whitespace():
    text = 'A  Stra\u00dfe e\u0301'
    result, spans = normalized_with_spans(text)
    assert result == 'a strasse é'
    assert text[spans[1][0]:spans[1][1]] == '  '
    sharp_s = result.index('ss')
    assert text[spans[sharp_s][0]:spans[sharp_s + 1][1]] == 'ß'
    last = spans[-1]
    assert text[last[0]:last[1]].endswith('e\u0301')
    normalized, spans = normalized_with_spans('a' * 5000)
    assert len(normalized) == len(spans) == 5000
    assert spans[-1] == (4999, 5000)
    assert normalized_with_spans('a' * 6, max_characters=5) is None


def test_cross_cluster_normalization_is_rejected_safely():
    # Hangul Jamo compose across base-character boundaries under NFKC.
    assert normalized_with_spans('\u1100\u1161') is None


def test_combining_sequence_limit_fails_safely():
    assert normalized_with_spans('a' + '\u0301' * 129) is None
