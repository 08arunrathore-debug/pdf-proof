"""Optional pinned veraPDF PDF/UA-1 machine validation."""
import re
import subprocess
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

VERSION = '1.30.4'
MAX_REPORT = 16 * 1024 * 1024


class UnsupportedVersion(ValueError):
    pass


def parse_report(data):
    if len(data) > MAX_REPORT or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
        raise ValueError('invalid validator report')
    root = ET.fromstring(data)
    versions = {node.get('id'): node.get('version') for node in root.findall('./buildInformation/releaseDetails')}
    if versions.get('core') != VERSION or versions.get('validation-model') != VERSION:
        raise UnsupportedVersion('unsupported validator version')
    reports = root.findall('./jobs/job/validationReport')
    if len(reports) != 1:
        raise ValueError('missing validation report')
    report = reports[0]
    if report.get('jobEndStatus') != 'normal' or report.get('profileName') != 'PDF/UA-1 validation profile':
        raise ValueError('unexpected validation profile or failed job')
    if report.get('isCompliant') not in ('true', 'false'):
        raise ValueError('missing validation status')
    details = report.find('details')
    if details is None:
        raise ValueError('missing validation details')
    findings = []
    seen = set()
    for rule in details.findall('rule'):
        if rule.get('status') not in ('passed', 'failed'):
            raise ValueError('invalid validator rule status')
        if rule.get('status') != 'failed':
            continue
        clause = rule.get('clause', '')
        test = rule.get('testNumber', '')
        specification = rule.get('specification', '')
        failed = rule.get('failedChecks', '')
        if specification != 'ISO 14289-1:2014' or not re.fullmatch(r'[0-9.]+', clause) or not test.isdigit() or not failed.isdigit() or int(failed) == 0:
            raise ValueError('invalid validator rule')
        identity = (clause, int(test))
        if identity in seen:
            raise ValueError('duplicate validator rule')
        seen.add(identity)
        findings.append({'module': 'accessibility', 'rule_id': f'veraPDF:{clause}:{test}',
                         'result_type': 'review', 'severity': 'high', 'source': 'verapdf', 'page': None,
                         'count': int(failed), 'profile': 'PDF/UA-1', 'validator_version': VERSION,
                         'description': 'A machine-verifiable PDF/UA-1 rule failed.',
                         'action': 'Review the upstream rule and correct the source document.'})
    if report.get('isCompliant') == 'true' and findings:
        raise ValueError('inconsistent validation status')
    if report.get('isCompliant') == 'false' and not findings:
        raise ValueError('missing failed rules')
    # Real XML includes aggregates. Reject contradictions instead of trusting
    # either the summary or the individual rules in isolation.
    for attribute, expected in (('failedRules', len(findings)),
                                ('failedChecks', sum(f['count'] for f in findings))):
        value = details.get(attribute)
        if value is not None and (not value.isdigit() or int(value) != expected):
            raise ValueError('inconsistent validation counts')
    return findings


def validate(executable, pdf, timeout):
    try:
        with tempfile.TemporaryDirectory(prefix='pdfproof-verapdf-') as directory:
            output = Path(directory) / 'report.xml'
            with output.open('wb') as stream:
                result = subprocess.run([str(executable), '--format', 'xml', '--flavour', 'ua1', str(pdf.resolve())],
                                        stdout=stream, stderr=subprocess.DEVNULL, timeout=timeout, check=False)
            if result.returncode not in (0, 1) or output.stat().st_size > MAX_REPORT:
                return {'status': 'failed', 'reason': 'validator_failed'}, []
            findings = parse_report(output.read_bytes())
            if result.returncode != (1 if findings else 0):
                return {'status': 'failed', 'reason': 'validator_invalid_report'}, []
            return {'status': 'completed', 'profile': 'PDF/UA-1', 'version': VERSION}, findings
    except subprocess.TimeoutExpired:
        return {'status': 'failed', 'reason': 'validator_timeout'}, []
    except UnsupportedVersion:
        return {'status': 'failed', 'reason': 'validator_wrong_version'}, []
    except OSError:
        return {'status': 'failed', 'reason': 'validator_unavailable'}, []
    except (ValueError, ET.ParseError):
        return {'status': 'failed', 'reason': 'validator_invalid_report'}, []
