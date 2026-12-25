"""Regression: catalog review findings are attributed to the catalog stage."""
import unittest
from pdfproof.accessibility import structure_findings
from pdfproof.coverage import apply_profile
from pdfproof.policy import evaluate, exit_code


class TestCatalogEvidence(unittest.TestCase):
    def test_combined_catalog_evidence_counts_review_findings(self):
        findings = structure_findings({'language_present': False, 'tagged': False})
        findings += [
            {'module': 'accessibility', 'rule_id': 'A11Y-ORDER-001',
             'source': 'tag_structure', 'result_type': 'review', 'page': 1},
            {'module': 'accessibility', 'rule_id': 'veraPDF:7.1:1',
             'source': 'verapdf', 'result_type': 'review', 'page': None},
            {'module': 'privacy', 'rule_id': 'PRIV-TERM-001',
             'source': 'page_text', 'result_type': 'confirmed_match', 'page': 1},
        ]
        document = {
            'findings': findings,
            'coverage': {
                'privacy': {'status': 'partial', 'stages': {}},
                'accessibility': {'status': 'partial', 'stages': {
                    'catalog_presence': {'status': 'completed', 'reason': 'presence_checked'},
                    'reading_order': {'status': 'partial', 'reason': 'limited_tag_mapping'},
                    'verapdf': {'status': 'completed', 'reason': 'machine_validation_completed'},
                }},
            },
        }
        apply_profile(document, 'combined', 1.0)
        stages = {x['stage']: x for x in document['inspection']['stages']}
        catalog = stages['catalog_presence']
        self.assertEqual(catalog['evidence']['finding_count'], 2)
        self.assertEqual(catalog['status'], 'completed')
        self.assertEqual(catalog['affected_pages'], [])
        self.assertEqual(catalog['affected_objects'], [])
        self.assertEqual(stages['reading_order']['evidence']['finding_count'], 1)
        self.assertEqual(stages['verapdf']['evidence']['finding_count'], 1)
        self.assertEqual(document['coverage']['accessibility']['status'], 'partial')
        self.assertEqual(document['inspection']['coverage']['completed'], 2)
        self.assertEqual(exit_code(evaluate([document])), 2)

    def test_catalog_evidence_outside_machine_and_tagged_profiles_cannot_change_gate(self):
        for profile, selected_stage, selected_status, reason in (
            ('pdfua-machine', 'verapdf', 'completed', 'machine_validation_completed'),
            ('tagged-order', 'reading_order', 'partial', 'limited_tag_mapping'),
        ):
            with self.subTest(profile=profile):
                document = {
                    'findings': structure_findings({'language_present': False, 'tagged': False}),
                    'coverage': {'privacy': {'status': 'skipped', 'reason': 'not_requested'},
                                 'accessibility': {'status': 'partial', 'stages': {
                                     'catalog_presence': {'status': 'completed', 'reason': 'presence_checked'},
                                     selected_stage: {'status': selected_status, 'reason': reason}
                                 }}},
                }
                apply_profile(document, profile, 1.0)
                stages = {x['stage']: x for x in document['inspection']['stages']}
                catalog = stages['catalog_presence']
                self.assertEqual(catalog['evidence']['finding_count'], 2)
                self.assertFalse(catalog['required'])
                self.assertFalse(catalog['requested'])
                self.assertEqual(document['coverage']['accessibility']['required_stages'], [selected_stage])
                self.assertEqual(document['inspection']['coverage']['required'], 1)
                self.assertEqual(document['coverage']['accessibility']['status'], selected_status)
                self.assertEqual(exit_code(evaluate([document])), 0 if profile == 'pdfua-machine' else 2)

    def test_present_catalog_counts_no_findings(self):
        document = {
            'findings': structure_findings({'language_present': True, 'tagged': True}),
            'coverage': {'privacy': {'status': 'partial', 'stages': {}},
                         'accessibility': {'status': 'partial', 'stages': {
                             'catalog_presence': {'status': 'completed', 'reason': 'presence_checked'}
                         }}},
        }
        apply_profile(document, 'combined', 1.0)
        stages = {x['stage']: x for x in document['inspection']['stages']}
        self.assertEqual(stages['catalog_presence']['evidence']['finding_count'], 0)


if __name__ == '__main__':
    unittest.main()
