"""Render the shared JSON result as a self-contained HTML review report."""
from html import escape


def render_html(report):
    e = lambda value: escape(str(value), quote=True)
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>PDF Proof report</title><style>body{font:16px system-ui,sans-serif;max-width:75rem;margin:2rem auto;padding:0 1rem;line-height:1.5;color:#172033}table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid #aab4c2;padding:.4rem;text-align:left;vertical-align:top}th{background:#edf2f7}code{overflow-wrap:anywhere}.partial,.failed{font-weight:bold;color:#8a3200}</style></head><body>',
             '<h1>PDF Proof report</h1>',
             f'<p>Schema version: {e(report["schema_version"])}. Findings: {sum(len(d["findings"]) for d in report["documents"])}.</p>']
    if 'policy' in report:
        parts.append(f'<p>Policy: {e(report["policy"]["status"])}; threshold: {e(report["policy"]["threshold"])}; blocking findings: {e(report["policy"]["blocking_findings"])}.</p>')
    for doc in report['documents']:
        parts.append(f'<section><h2>{e(doc["file"])}</h2>')
        parts.append(f'<p>SHA-256: <code>{e(doc.get("sha256", "unavailable"))}</code></p>')
        if 'error' in doc:
            parts.append(f'<p class="failed">Inspection error: {e(doc["error"])}</p>')
        if doc.get('verapdf'):
            parts.append(f'<p>veraPDF: {e(doc["verapdf"]["status"])} ({e(doc["verapdf"].get("reason", doc["verapdf"].get("profile", "")))})</p>')
        if doc.get('reading_order') and doc['reading_order']['status'] != 'not_requested':
            parts.append(f'<p>Reading-order comparison: {e(doc["reading_order"]["status"])}; approval: {e(doc["reading_order"].get("approval", "not_verified"))}</p>')
            if doc['reading_order'].get('alignment'):
                parts.append(f'<p>Reading-order alignment: {e(doc["reading_order"]["alignment"])}</p>')
            if doc['reading_order'].get('sequence'):
                parts.append(f'<p>Tagged sequence (page / MCID): {e(doc["reading_order"]["sequence"])}</p>')
        if 'inventory' in doc:
            inventory = doc['inventory']
            parts.append(f'<p>Embedded-file references by source: {e(inventory.get("embedded_references_by_source", {}))}; contents inspected: {e(inventory.get("embedded_file_contents_inspected", False))}.</p>')
        parts.append('<h3>Coverage</h3><table><thead><tr><th>Check</th><th>Status</th><th>Reason</th></tr></thead><tbody>')
        for name, coverage in doc['coverage'].items():
            if coverage.get('scope'):
                parts.append(f'<tr><td>{e(name)} scope</td><td colspan="2">{e(coverage["scope"])}</td></tr>')
            parts.append(f'<tr><td>{e(name)}</td><td>{e(coverage["status"])}</td><td>{e(coverage["reason"])}</td></tr>')
            for stage, detail in coverage.get('stages', {}).items():
                parts.append(f'<tr><td>{e(name)} / {e(stage)}</td><td>{e(detail["status"])}</td><td>{e(detail["reason"])}</td></tr>')
        parts.append('</tbody></table>')
        if doc.get('page_coverage'):
            parts.append('<h3>Page coverage</h3><ul>')
            for page in doc['page_coverage']:
                parts.append(f'<li>Page {e(page["page"])}: {e(page["reason"])}</li>')
            parts.append('</ul>')
        parts.append('<h3>Findings</h3>')
        if not doc['findings']:
            parts.append('<p>No findings reported. Check coverage before interpreting this result.</p>')
        else:
            parts.append('<table><thead><tr><th>Rule</th><th>Severity / result</th><th>Location / source</th><th>Details</th></tr></thead><tbody>')
            for finding in doc['findings']:
                location = f'Page {finding["page"]}' if finding.get('page') is not None else 'Document'
                details = f'{finding.get("description", "")} Count: {finding.get("count", 1)}. {finding.get("action", "")}'
                if finding.get('changes'):
                    details += f' Classification: {finding.get("classification", "unresolved")}. Changed block references: {finding["changes"]}.'
                if finding.get('bounds'):
                    details += f' Normalized bounds: {finding["bounds"]}.'
                parts.append(f'<tr><td>{e(finding["rule_id"])}</td><td>{e(finding["severity"])} / {e(finding["result_type"])}</td><td>{e(location)} / {e(finding["source"])}</td><td>{e(details)}</td></tr>')
            parts.append('</tbody></table>')
        parts.append('</section>')
    parts.append('</body></html>')
    return ''.join(parts)
