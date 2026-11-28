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
