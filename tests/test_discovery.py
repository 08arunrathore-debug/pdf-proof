from pdfproof.discovery import ContactDiscovery


def test_public_contact_followed_by_prose_and_unrelated_numbers():
    discovery = ContactDiscovery()
    findings = discovery.inspect_page('Contact help@example.org for assistance. Total 2026-11-28.', 1)
    assert [item['pattern'] for item in findings] == ['email']
    assert findings[0]['result_type'] == 'review'


def test_limit_fails_closed():
    import pytest
    discovery = ContactDiscovery(limit=1)
    with pytest.raises(ValueError):
        discovery.inspect_page('a@example.org b@example.org', 1)


def test_labelled_contact_fixture_precision_and_recall():
    # Small synthetic controls, not a real-world estimate.
    cases = [
        ('Call +14155552671', 'phone'),
        ('Call +1 (415)555-2671', 'phone'),
        ('Call +44 20 7946 0958', 'phone'),
        ('Call (020) 7946 0958', 'phone'),
        ('Contact first.last+tag@example.org', 'email'),
        ('Contact help@sub.example.org', 'email'),
        ('Date 2026-11-28', None),
        ('Version v1.2.3', None),
        ('invalid..name@example.org', None),
        ('name@-example.org', None),
        ('name@example-.org', None),
        ('ID 1234567890123456789', None),
    ]
    for text, expected in cases:
        findings = ContactDiscovery().inspect_page(text, 1)
        assert [f['pattern'] for f in findings] == ([] if expected is None else [expected])
        assert all(f['result_type'] == 'review' for f in findings)
        assert text not in str(findings)
