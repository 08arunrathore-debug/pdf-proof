"""Self-contained, escaped HTML reports for offline document review."""
from html import escape
import json
from importlib.resources import files
import re


def text(value):
    return escape(str(value), quote=True)


def label(value):
    return text({'ocr': 'OCR', 'verapdf': 'veraPDF'}.get(str(value), str(value).replace('_', ' ').capitalize()))


def badge(value):
    tone = {'completed': 'good', 'passed': 'good', 'partial': 'caution',
            'incomplete': 'caution', 'failed': 'danger', 'blocked': 'danger',
            'high': 'danger', 'critical': 'danger', 'medium': 'caution'}.get(value, 'neutral')
    return f'<span class="badge {tone}" data-value="{text(value)}">{label(value)}</span>'


def refs(items):
    if not items:
        return '<span class="muted">None</span>'
    return ', '.join(f'Page {text(item.get("page", "?"))} · MCID {text(item.get("mcid", "?"))}'
                     + (f' · stream {text(item["stream"])}' if item.get('stream') is not None else '')
                     for item in items)


TITLES = {
    'PRIV-TERM-001': 'Sensitive term found in page text',
    'PRIV-OVERLAY-001': 'An overlay overlaps matched text',
    'PRIV-OVERLAY-002': 'A painted path may overlap matched text',
    'PRIV-OVERLAY-003': 'Overlapping painted paths may obscure matched text',
    'PRIV-OVERLAY-004': 'A later image may obscure matched text',
    'PRIV-CONTACT-001': 'Potential contact detail',
    'A11Y-ORDER-001': 'Tagged reading order or content changed',
    'A11Y-ORDER-002': 'Repeated blocks need alignment review',
    'A11Y-LANG-001': 'Document language is missing',
    'A11Y-TAGS-001': 'Document tags are missing',
}


FILTERS = ('document', 'severity', 'page', 'rule', 'source', 'type', 'coverage')


def filter_values(doc, finding, number):
    return {'document': str(number), 'severity': str(finding.get('severity', 'unknown')),
            'page': str(finding.get('page') or 'Document level'), 'rule': str(finding['rule_id']),
            'source': str(finding.get('source', 'unknown')),
            'type': str(finding.get('result_type', 'review')),
            'coverage': str(doc.get('coverage', {}).get(finding.get('module'), {}).get('status', 'unknown'))}


def report_filters(documents):
    """Native radio/CSS filters preserve the script-free offline contract.

    Only generated numeric tokens enter CSS selectors; evidence stays escaped
    HTML text. Unsupported :has() browsers continue to display all findings.
    """
    values = [filter_values(doc, finding, number) for number, doc in enumerate(documents, 1)
              for finding in doc['findings']]
    mapping = {field: {value: str(index) for index, value in enumerate(
        sorted({row[field] for row in values}), 1)} for field in FILTERS}
    css = []
    parts = ['<section class="report-filters" aria-labelledby="filter-title"><h2 id="filter-title">Filter findings</h2>',
             '<p>Filters change the displayed findings only. Full totals, coverage and the release decision stay unchanged. '
             'Reset filters if no matching findings appear. Printing uses the current filtered view.</p><form>']
    for field in FILTERS:
        parts.append(f'<details><summary>{label(field)}</summary><fieldset><legend>{label(field)} filter</legend>'
                     f'<label><input type="radio" name="filter-{field}" value="all" checked> All</label>')
        for value, token in list(mapping[field].items())[:256]:
            control = f'filter-{field}-{token}'
            parts.append(f'<label for="{control}"><input type="radio" name="filter-{field}" id="{control}" '
                         f'value="{token}"> {text(value)}</label>')
            css.append(f'main:has(#{control}:checked) .finding:not([data-filter-{field}="{token}"]){{display:none!important}}')
        if len(mapping[field]) > 256:
            parts.append('<p>Only the first 256 filter values are listed. All retains every finding.</p>')
        parts.append('</fieldset></details>')
    parts.append('<button type="reset">Reset filters</button></form>'
                 '<p class="filter-support">Filtering needs a browser with CSS :has() support. '
                 'Without it, all findings remain visible. Reports require no JavaScript or network access.</p></section>')
    return mapping, ''.join(css), ''.join(parts)


def render_html(report):
    documents = report['documents']
    findings = [f for d in documents for f in d['findings']]
    confirmed = sum(f.get('result_type') == 'confirmed_match' for f in findings)
    reviews = sum(f.get('result_type') == 'review' for f in findings)
    policy = report.get('policy', {})
    state = policy.get('status', 'not_evaluated')
    headline, explanation = {
        'incomplete': ('Coverage needs attention', 'Required checks are incomplete or failed. Findings are retained; this is not a passing result.'),
        'blocked': ('Blocking findings need attention', 'The declared checks completed with findings at or above the selected blocking threshold.'),
        'passed': ('Declared checks completed', 'No findings meet the selected blocking threshold. This result applies only to the declared scope.'),
    }.get(state, ('Review the inspection results', 'Read findings and coverage together before making a publication decision.'))
    filter_mapping, filter_css, filter_controls = report_filters(documents)
    css = files('pdfproof').joinpath('ui/report.css').read_text(encoding='utf-8')
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             f'<title>PDF Proof report</title><style>{css}{filter_css}</style></head><body>',
             '<a class="skip" href="#main">Skip to report</a>',
             '<header class="topbar"><span class="brand"><span aria-hidden="true" class="logo">P</span> PDF Proof</span><span>OFFLINE REVIEW REPORT</span></header>',
             '<main id="main" tabindex="-1"><div class="eyebrow">DOCUMENT ASSURANCE</div>',
             '<h1>PDF Proof report</h1><p class="intro">A clearer view of privacy findings, accessibility changes, and inspection coverage.</p>',
             f'<section class="policy {"alert" if state in ("incomplete", "blocked") else ""}" data-policy="{text(state)}" aria-labelledby="policy-title">',
             f'<div>{badge(state)}<h2 id="policy-title">{headline}</h2><p>{explanation}</p></div>',
             f'<div class="policy-meta">Blocking threshold <strong>{label(policy.get("threshold", "not_set"))}</strong>'
             f'<span>Blocking findings: {"Yes" if policy.get("blocking_findings") else "No"}</span></div></section>',
             '<section class="metrics" aria-label="Report summary">']
    for title, count, subtitle in [('Documents', len(documents), 'Included in this report'),
                                    ('Findings', len(findings), 'Finding records, not occurrence totals'),
                                    ('Confirmed matches', confirmed, 'Sensitive term matches'),
                                    ('Review items', reviews, 'Human assessment required')]:
        parts.append(f'<div role="group" aria-label="{title}: {count}."><span>{title}</span><strong>{count:02d}</strong><small>{subtitle}</small></div>')
    parts.append('</section><nav class="document-nav" aria-label="Documents in this report"><span>JUMP TO DOCUMENT</span>')
    for i, doc in enumerate(documents, 1):
        name = re.split(r'[/\\]', doc['file'])[-1]
        parts.append(f'<a href="#document-{i}" aria-label="Document {i}: {text(name)}">{text(name)}</a>')
    parts.append('</nav>')
    if findings:
        parts.append(filter_controls)
        parts.append('<p class="print-filter-warning">This printed report is filtered. '
                     'Reset filters before printing a complete findings list.</p>')
    for i, doc in enumerate(documents, 1):
        name = re.split(r'[/\\]', doc['file'])[-1]
        parts.append(f'<section class="document" id="document-{i}" aria-labelledby="document-title-{i}">'
                     f'<div class="document-heading"><div><div class="eyebrow">DOCUMENT {i:02d}</div>'
                     f'<h2 id="document-title-{i}">{text(name)}</h2></div><span class="document-count">{len(doc["findings"])} findings</span></div>')
        if doc.get('error'):
            parts.append(f'<p class="error"><strong>Inspection could not complete.</strong> Reason: <code>{text(doc["error"])}</code>. No findings does not mean this input is clear.</p>')
        if doc.get('inspection'):
            inspection = doc['inspection']
            measured = inspection['coverage']
            parts.append(f'<p><strong>Inspection profile:</strong> {text(inspection["profile"])} · '
                         f'{text(measured["completed"])}/{text(measured["required"])} mandatory stages completed '
                         f'({text(round(measured["percentage"], 1))}%). '
                         f'Duration: {text(round(inspection["duration_seconds"], 3))} seconds.</p>'
                         f'<p>{text(inspection["scope_statement"])}</p>')
        parts.append('<div class="coverage-summary" aria-label="Module coverage">')
        for module, coverage in doc['coverage'].items():
            parts.append(f'<div><strong>{label(module)}</strong>{badge(coverage["status"])}'
                         f'<span>{label(coverage["reason"])}</span>')
            if coverage.get('scope'):
                parts.append(f'<small>Scope: {text(coverage["scope"])}</small>')
            parts.append('</div>')
        parts.append(f'</div><nav class="section-nav" aria-label="Document {i} sections"><a href="#findings-{i}">Findings</a><a href="#coverage-{i}">Coverage</a><a href="#main">Back to top</a></nav><h3 id="findings-{i}" class="section-title">Findings <span>Review the issue, location, and recommended next step.</span></h3>')
        if not doc['findings']:
            parts.append('<div class="empty"><strong>No findings reported.</strong><p>Check coverage before interpreting this result. Unsupported or failed checks may leave content uninspected.</p></div>')
        for number, finding in enumerate(doc['findings'], 1):
            rule = finding['rule_id']
            title = TITLES.get(rule, 'PDF/UA-1 machine rule failed' if finding.get('source') == 'verapdf' else finding.get('description', rule))
            if rule == 'PRIV-TERM-001' and finding.get('source') != 'page_text':
                title = 'Sensitive term found in stored PDF content'
            kind = 'Confirmed match' if finding.get('result_type') == 'confirmed_match' else 'Review item'
            location = f'Page {finding["page"]}' if finding.get('page') is not None else 'Document level'
            attributes = ' '.join(f'data-filter-{field}="{filter_mapping[field][value]}"'
                                  for field, value in filter_values(doc, finding, i).items())
            parts.append(f'<article class="finding" {attributes} aria-labelledby="finding-{i}-{number}">'
                         f'<div class="finding-top"><span class="rule">{text(rule)}</span>{badge(finding["severity"])}'
                         f'<span class="finding-kind">{kind}</span></div>'
                         f'<h4 id="finding-{i}-{number}">{text(title)}</h4>'
                         f'<p class="description">{text(finding.get("description", ""))}</p>'
                         f'<div class="finding-meta"><span>{text(location)}</span><span>Source: {text(finding.get("source", "unknown"))}</span>'
                         f'<span>Count: {text(finding.get("count", 1))}.</span><span>{label(finding.get("module", "unknown"))}</span></div>'
                         f'<div class="action"><strong>Next step</strong><p>{text(finding.get("action", "Review this finding."))}</p></div>')
            if finding.get('changes'):
                parts.append(f'<div class="change-summary"><strong>Classification: {text(finding.get("classification", "unresolved"))}</strong>'
                             '<p>Structural references locate changes in the tagged sequence. They are not visual page rectangles.</p></div>'
                             '<div class="table-scroll" role="region" aria-label="Changed block references" tabindex="0"><table><caption>Changed block references</caption>'
                             '<thead><tr><th scope="col">Change</th><th scope="col">Approved export</th><th scope="col">Candidate export</th></tr></thead><tbody>')
                for change in finding['changes']:
                    parts.append(f'<tr><th scope="row">{label(change["change"])}<br><small>{label(change.get("explanation", "unclassified"))}</small></th><td>{refs(change["before"])}</td><td>{refs(change["after"])}</td></tr>')
                parts.append('</tbody></table></div>')
            if finding.get('bounds'):
                parts.append('<details class="evidence"><summary>Location evidence · normalized bounds</summary>'
                             '<p>Displayed page coordinates, from 0 to 1 with a top-left origin. Geometry alone does not prove final visibility or visual coverage.</p>'
                             f'<pre>{text(finding["bounds"])}</pre></details>')
            if finding.get('object_reference'):
                parts.append('<details class="evidence"><summary>Stored-content object reference</summary>'
                             '<p>This identifies an inspected container in the original PDF. '
                             'It is not a visible text rectangle or proof of which appearance state is displayed.</p>'
                             f'<pre>{text(json.dumps(finding["object_reference"], indent=2))}</pre></details>')
            if finding.get('location_reason'):
                parts.append(f'<p>Location not verified: <code>{text(finding["location_reason"])}</code>.</p>')
            parts.append('</article>')
        parts.append(f'<h3 id="coverage-{i}" class="section-title">Coverage details <span>Completed, partial, skipped, and failed stages remain distinct.</span></h3>'
                     '<div class="table-scroll" role="region" aria-label="Inspection coverage" tabindex="0"><table><caption>Module and stage coverage</caption>'
                     '<thead><tr><th scope="col">Check / stage</th><th scope="col">Status</th><th scope="col">Reason</th></tr></thead><tbody>')
        for module, coverage in doc['coverage'].items():
            parts.append(f'<tr class="module-row"><th scope="row">{label(module)}</th><td>{badge(coverage["status"])}</td><td><code>{text(coverage["reason"])}</code></td></tr>')
            for stage, detail in coverage.get('stages', {}).items():
                hint = ''
                evidence_details = ''
                if doc.get('inspection'):
                    observed = next((item for item in doc['inspection']['stages']
                                     if item['module'] == module and item['stage'] == stage), None)
                    description = ('Not applicable: absence verified' if observed and observed['applicable'] is False
                                   else 'Required for profile' if stage in coverage.get('required_stages', [])
                                   else 'Outside selected profile')
                    hint = f'<small>{description}</small>'
                    if observed:
                        evidence_details = ('<details><summary>Stage evidence and applicability</summary><pre>' +
                                            text(json.dumps(observed, ensure_ascii=False, indent=2)) + '</pre></details>')
                parts.append(f'<tr data-stage="{text(stage)}"><th scope="row" class="stage">{label(stage)}{hint}</th><td>{badge(detail["status"])}</td><td><code>{text(detail["reason"])}</code>{evidence_details}</td></tr>')
        parts.append('</tbody></table></div>')
        if doc.get('page_coverage'):
            parts.append('<h4>Page coverage limitations</h4><ul class="page-coverage">')
            for page in doc['page_coverage']:
                parts.append(f'<li>Page {text(page["page"])}: <code>{text(page["reason"])}</code></li>')
            parts.append('</ul>')
        parts.append('<details class="technical"><summary>Document identity &amp; technical details</summary><dl>'
                     f'<dt>Document reference</dt><dd>{text(doc["file"])}</dd><dt>SHA-256</dt><dd><code>{text(doc.get("sha256", "unavailable"))}</code></dd>')
        if doc.get('verapdf'):
            validator = doc['verapdf']
            parts.append(f'<dt>veraPDF</dt><dd>{text(validator["status"])} · {text(validator.get("reason", validator.get("profile", "")))} · {text(validator.get("version", "version unavailable"))}</dd>')
        order = doc.get('reading_order', {})
        if order.get('status', 'not_requested') != 'not_requested':
            parts.append(f'<dt>Reading-order comparison</dt><dd>{text(order["status"])} · approval: {text(order.get("approval", "not_verified"))}'
                         f'<br>Alignment: {text(order.get("alignment") or "unavailable")}</dd>')
            if order.get('sequence'):
                parts.append(f'<dt>Tagged sequence (page / MCID)</dt><dd>{refs(order["sequence"])}</dd>')
        if 'inventory' in doc:
            inventory = doc['inventory']
            parts.append(f'<dt>Embedded-file references by source</dt><dd><code>{text(inventory.get("embedded_references_by_source", {}))}</code></dd>'
                         f'<dt>Embedded-file contents inspected</dt><dd>{text(inventory.get("embedded_file_contents_inspected", False))}</dd>')
            pages = inventory.get('page_object_inventory', [])
            if pages:
                parts.append('<dt>Page object inventory</dt><dd><div class="table-scroll"><table class="object-inventory"><caption>Object presence only; content is not inspected here. Incomplete counts are lower bounds.</caption><thead><tr>'
                             '<th scope="col">Page</th><th scope="col">Inspection status</th><th scope="col">Reason</th><th scope="col">Native text</th><th scope="col">Text objects</th>'
                             '<th scope="col">Images</th><th scope="col">Forms</th><th scope="col">Paths</th>'
                             '<th scope="col">Shading</th><th scope="col">Other</th>'
                             '<th scope="col">Image-only candidate</th></tr></thead><tbody>')
                for record in pages:
                    count = record.get('object_counts', {})
                    candidate = ('Unknown' if record.get('image_only_candidate') is None else
                                 'Yes' if record['image_only_candidate'] else 'No')
                    parts.append(f'<tr><th scope="row">{text(record.get("page"))}</th>'
                                 f'<td>{text(record.get("status", "unknown"))}</td>'
                                 f'<td>{text(record.get("reason", "unavailable"))}</td>'
                                 f'<td>{text(record.get("native_text_present"))}</td>'
                                 f'<td>{text(count.get("text", "unknown"))}</td>'
                                 f'<td>{text(count.get("image", "unknown"))}</td>'
                                 f'<td>{text(count.get("form", "unknown"))}</td>'
                                 f'<td>{text(count.get("path", "unknown"))}</td>'
                                 f'<td>{text(count.get("shading", "unknown"))}</td>'
                                 f'<td>{text(count.get("other", "unknown"))}</td>'
                                 f'<td>{text(candidate)}</td></tr>')
                parts.append('</tbody></table></div></dd>')
        parts.append('</dl></details></section>')
    parts.append(f'<footer><strong>PDF Proof</strong><span>Schema version: {text(report["schema_version"])} · Self-contained offline report</span>'
                 '<p>Keep reports private. A finding is evidence to review; missing findings do not establish complete PDF privacy or accessibility.</p></footer></main></body></html>')
    return ''.join(parts)
