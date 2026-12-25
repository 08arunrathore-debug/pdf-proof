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
PROFILE_SCOPES = {
    'native-text': 'Supplied terms in supported native page text only; metadata, fields, OCR and prior revisions are excluded.',
    'standard-privacy': 'Supplied terms in strictly supported native page text and selected reachable string fields v2, including supported native annotation appearances; optional-layer content, embedded payloads, prior revisions, unselected keys/value types and visual redaction certification are excluded.',
    'extended-privacy': 'Supported privacy extractors and limited contact/overlay observations; unsupported representations remain incomplete.',
    'ocr-assisted': 'Native text, selected fields and local rendered-page OCR; OCR findings require review and do not prove exhaustive recognition.',
    'pdfua-machine': 'Pinned PDF/UA-1 machine rules only; human accessibility review and reading-order approval are excluded.',
    'tagged-order': 'Supported tag-sequence comparison against an approved baseline; human reading-order judgment is excluded.',
    'combined': 'Requested privacy and accessibility stages, preserving every required unsupported, failed or partial result.',
}


def stage_evidence(document, module, stage):
    """Attribute findings to their actual stage without copying document text."""
    sources = {
        'native_text': {'page_text'}, 'contact_discovery': {'contact_pattern'},
        'ocr': {'rendered_page_ocr'}, 'verapdf': {'verapdf'},
        'reading_order': {'tag_structure'}, 'catalog_presence': {'document_catalog'},
    }
    matched = []
    for finding in document.get('findings', []):
        if finding.get('module') != module:
            continue
        source = finding.get('source')
        if stage == 'native_text':
            belongs = source == 'page_text' and finding.get('rule_id') == 'PRIV-TERM-001'
        elif stage == 'overlay_assessment':
            belongs = finding.get('rule_id', '').startswith('PRIV-OVERLAY-')
        elif stage == 'contact_discovery':
            belongs = finding.get('rule_id') == 'PRIV-CONTACT-001'
        elif stage == 'object_fields':
            belongs = finding.get('rule_id') == 'PRIV-TERM-001' and source != 'page_text'
        else:
            belongs = source in sources.get(stage, set())
        if belongs:
            matched.append(finding)
    pages = {item['page'] for item in matched if type(item.get('page')) is int}
    if stage == 'native_text':
        pages.update(item['page'] for item in document.get('page_coverage', [])
                     if type(item.get('page')) is int)
    objects = []
    if stage == 'reading_order':
        for finding in matched:
            for change in finding.get('changes', []):
                for ref in change.get('before', []) + change.get('after', []):
                    # Only verified numeric structural references are copied.
                    safe = {key: ref[key] for key in ('page', 'mcid', 'stream')
                            if type(ref.get(key)) is int}
                    if 'page' in safe:
                        pages.add(safe['page'])
                    if safe and safe not in objects:
                        objects.append(safe)
    return {'source': 'inspection_stage_result', 'finding_count': len(matched)}, sorted(pages), objects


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
            observations.append({
                'module': module, 'stage': None, 'requested': False,
                'applicable': None, 'required': False, 'status': 'not_requested',
                'reason': 'module_outside_selected_profile', 'evidence': {},
                'affected_pages': [], 'affected_objects': [],
                'location_status': 'not_requested', 'duration_seconds': None,
                'duration_reason': 'not_requested'})
            continue
        declared_required = requirements[module]
        required = list(declared_required)
        stages = record.setdefault('stages', {})
        if profile == 'standard-privacy' and module == 'privacy':
            observed = document.get('stage_observations', {}).get('object_fields')
            if observed is not None:
                stages['object_fields'] = {'status': observed['status'], 'reason': observed['reason']}
                if observed.get('absence_verified') is True and observed['status'] == 'completed':
                    stages['object_fields'] = {'status': 'skipped', 'reason': 'selected_field_absence_verified'}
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
            evidence, affected_pages, affected_objects = stage_evidence(document, module, name)
            observed = document.get('stage_observations', {}).get(name)
            if observed is not None:
                evidence['inspection'] = observed
                if name == 'object_fields':
                    affected_objects = observed.get('references', [])
                    affected_pages = sorted(set(affected_pages) | {
                        ref['page'] for ref in affected_objects if type(ref.get('page')) is int})
            applicable = None if document.get('error') or status in ('unsupported', 'skipped', 'not_requested') else True
            if (profile == 'standard-privacy' and name == 'object_fields' and
                    not document.get('error') and observed and observed.get('absence_verified') is True and
                    observed.get('status') == 'completed'):
                applicable = False
                required.remove(name)
            observations.append({
                'module': module, 'stage': name, 'requested': mandatory,
                'applicable': applicable,
                'applicability_reason': 'selected_field_absence_verified' if applicable is False else
                                        'stage_execution_observed' if applicable is True else 'not_determined',
                'required': mandatory, 'status': status,
                'reason': stage.get('reason', 'stage_reason_unavailable'),
                'evidence': evidence,
                'affected_pages': affected_pages,
                'affected_objects': affected_objects,
                'location_status': ('verified_inspected_containers' if name == 'object_fields' and affected_objects
                                    else 'verified_finding_references' if affected_pages or affected_objects
                                    else 'no_verified_location_evidence'),
                'duration_seconds': measured,
                'duration_reason': 'measured' if measured is not None else 'stage_not_measured_or_not_executed'})
        record['required_stages'] = list(required)
        complete = all(stages[name].get('status') == 'completed' for name in required)
        failed = any(stages[name].get('status') == 'failed' for name in required)
        record.update(status='completed' if complete else 'failed' if failed else 'partial',
                      reason='profile_requirements_completed' if complete else 'required_stages_incomplete')
    selected = [item for item in observations if item['required'] and item['applicable'] is not False]
    completed = sum(item['status'] == 'completed' for item in selected)
    document['inspection'] = {
        'contract_version': 1, 'profile': profile,
        'scope_statement': PROFILE_SCOPES[profile] + ' Excluded content is not certified safe.',
        'stages': observations,
        'coverage': {'completed': completed, 'required': len(selected),
                     'declared_required': sum(item['required'] for item in observations),
                     'not_applicable': sum(item['required'] and item['applicable'] is False for item in observations),
                     'percentage': 100 * completed / len(selected) if selected else 0,
                     'denominator': 'mandatory applicable profile stages; unknown applicability remains required; verified absence excluded'},
        'duration_seconds': duration_seconds,
    }
