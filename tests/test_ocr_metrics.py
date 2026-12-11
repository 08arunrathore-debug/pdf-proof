from scripts.benchmark_ocr import distance, normalized


def test_character_error_measure_counts_edits_and_preserves_case():
    assert distance('kitten', 'sitting') == 3
    assert distance('भारत', 'भारत') == 0
    assert distance('ABC', 'abc') == 3
    assert normalized('one\n two  three') == 'one two three'
