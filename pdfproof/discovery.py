"""Conservative contact pattern discovery for human review, not policy blocks."""
import re
from collections import Counter

EMAIL = re.compile(r'(?<![\w.+-])[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w-])')
PHONE = re.compile(r'(?<![\w\d])(?:\+[1-9]\d{7,14}|(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?|\d{2,4}[ .-])\d{3,4}[ .-]\d{3,4})(?![\w\d])')


class ContactDiscovery:
    def __init__(self, limit=10000):
        self.identifiers = {}
        self.limit = limit
        self.total = 0

    def inspect_page(self, text, page):
        results = []
        for kind, pattern in [('email', EMAIL), ('phone', PHONE)]:
            counts = Counter()
            for match in pattern.finditer(text):
                self.total += 1
                if self.total > self.limit:
                    raise ValueError('contact discovery limit')
                value = match.group()
                if kind == 'email':
                    local, domain = value.rsplit('@', 1)
                    if (local.startswith('.') or local.endswith('.') or '..' in local or
                            any(label.startswith('-') or label.endswith('-') for label in domain.split('.'))):
                        continue
                key = (kind, value.casefold() if kind == 'email' else ''.join(c for c in value if c.isdigit()))
                if key not in self.identifiers:
                    self.identifiers[key] = len(self.identifiers) + 1
                counts[self.identifiers[key]] += 1
            for identifier, count in counts.items():
                results.append({'module': 'privacy', 'rule_id': 'PRIV-CONTACT-001',
                                'result_type': 'review', 'severity': 'info', 'source': 'page_text',
                                'page': page, 'pattern': kind, 'occurrence_group': identifier,
                                'count': count, 'description': 'A potential contact detail was found.',
                                'action': 'Review whether this contact detail should be public.'})
        return results
