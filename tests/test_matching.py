from pdfproof.matching import normalized_with_spans


def test_normalized_spans_cover_expansion_combining_and_whitespace():
    text = 'A  Stra\u00dfe e\u0301'
    result, spans = normalized_with_spans(text)
    assert result == 'a strasse é'
    sharp_s = result.index('ss')
    assert text[spans[sharp_s][0]:spans[sharp_s + 1][1]] == 'ß'
    last = spans[-1]
    assert text[last[0]:last[1]].endswith('e\u0301')
    assert normalized_with_spans('a' * 4097) is None
