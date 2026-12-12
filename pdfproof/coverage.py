"""Versioned profile contracts derived from observed inspection results.

A profile describes a bounded inspection, never universal document safety.
Unknown applicability and missing mandatory results fail closed.
"""
PROFILES = {
    'native-text': {'privacy': ('native_text',)},
    'standard-privacy': {'privacy': ('native_text', 'object_fields')},
    'extended-privacy': {'privacy': ('native_text', 'object_fields', 'contact_discovery', 'overlay_assessment')},
    'ocr-assisted': {'privacy': ('native_text', 'object_fields', 'ocr')},
    'pdfua-machine': {'accessibility': ('verapdf',)},
    'tagged-order': {'accessibility': ('reading_order',)},
    'combined': {
        'privacy': ('native_text', 'object_fields', 'contact_discovery', 'overlay_assessment'),
        'accessibility': ('catalog_presence', 'reading_order', 'verapdf')},
}
STATES = {'completed', 'partial', 'failed', 'unsupported', 'skipped', 'not_requested'}


def apply_profile(document, profile, duration_seconds):
    """Attach canonical observations and derive module outcomes from requirements.

    Missing timings explicitly remain null, including aborted worker results.
    Total duration is measured by the caller and includes validator execution.
    """
    requirements = PROFILES[profile]
    observations = []
    for module in requirements:
        document['coverage'].setdefault(module, {'status': 'unsupported',
                                                'reason': 'module_result_missing'})
    for module, record in document['coverage'].items():
        requested = module in requirements
        if not requested:
            record.update(status='skipped', reason='not_requested')
            continue
        required = requirements[module]
        stages = record.setdefault('stages', {})
        # Whole-document failures invalidate even a previously completed stage.
        if document.get('error'):
            for name in required:
                stages[name] = {'status': 'failed', 'reason': document['error']}
        for name in required:
            stages.setdefault(name, {'status': 'unsupported', 'reason': 'required_stage_result_missing'})
        record['required_stages'] = list(required)
        for name, stage in stages.items():
            status = stage.get('status', 'unsupported')
            if status not in STATES:
                status = 'unsupported'
            mandatory = name in required
            measured = document.get('stage_timings', {}).get(name)
            affected_pages = sorted({finding['page'] for finding in document.get('findings', [])
                                     if finding.get('module') == module and
                                     isinstance(finding.get('page'), int)})
            if name == 'native_text':
                affected_pages = sorted(set(affected_pages) | {
                    item['page'] for item in document.get('page_coverage', [])
                    if isinstance(item.get('page'), int)})
            observations.append({
                'module': module, 'stage': name, 'requested': mandatory,
                'applicable': None if status in ('unsupported', 'skipped', 'not_requested') else True,
                'required': mandatory, 'status': status,
                'reason': stage.get('reason', 'stage_reason_unavailable'),
                'evidence': {'source': 'inspection_stage_result'},
                'affected_pages': affected_pages if name == 'native_text' else [],
                'affected_objects': [],
                'location_status': 'verified_page_evidence_only' if name == 'native_text' else 'not_recorded_by_stage',
                'duration_seconds': measured,
                'duration_reason': 'measured' if measured is not None else 'stage_not_measured_or_not_executed'})
        complete = all(stages[name].get('status') == 'completed' for name in required)
        failed = any(stages[name].get('status') == 'failed' for name in required)
        record.update(status='completed' if complete else 'failed' if failed else 'partial',
                      reason='profile_requirements_completed' if complete else 'required_stages_incomplete')
    selected = [item for item in observations if item['required']]
    completed = sum(item['status'] == 'completed' for item in selected)
    document['inspection'] = {
        'contract_version': 1, 'profile': profile,
        'scope_statement': 'Only the mandatory stages of the selected profile are evaluated; excluded content is not certified safe.',
        'stages': observations,
        'coverage': {'completed': completed, 'required': len(selected),
                     'percentage': 100 * completed / len(selected) if selected else 0,
                     'denominator': 'mandatory profile stages; unknown applicability remains required'},
        'duration_seconds': duration_seconds,
    }
