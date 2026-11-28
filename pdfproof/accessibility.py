"""Preliminary document-level structure checks, not PDF/UA validation."""


def structure_findings(inventory):
    checks = [
        ('language_present', 'A11Y-LANG-001', 'Document language is missing or empty.',
         'Set the document language in the source authoring tool and export again.'),
        ('tagged', 'A11Y-TAGS-001', 'A document structure tree was not found.',
         'Export a tagged PDF and inspect its reading order.'),
    ]
    return [{'module': 'accessibility', 'rule_id': rule, 'result_type': 'review',
             'severity': 'high', 'source': 'document_catalog', 'page': None,
             'description': description, 'action': action}
            for field, rule, description, action in checks if not inventory[field]]
