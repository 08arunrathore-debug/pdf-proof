"""Release policy: incomplete coverage takes precedence over findings."""
LEVELS = {'info': 0, 'low': 1, 'medium': 2, 'high': 3, 'critical': 4}


def evaluate(documents, threshold='high'):
    if threshold not in LEVELS:
        raise ValueError('invalid severity threshold')
    incomplete = any(record['status'] in ('partial', 'failed')
                     for document in documents for record in document['coverage'].values())
    # Review items remain human decisions; confirmed matches and validator rules can block.
    blocked = any((f.get('result_type') == 'confirmed_match' or f.get('source') == 'verapdf')
                  and LEVELS.get(f.get('severity'), -1) >= LEVELS[threshold]
                  for document in documents for f in document['findings'])
    return {'status': 'incomplete' if incomplete else ('blocked' if blocked else 'passed'),
            'blocking_findings': blocked, 'threshold': threshold}


def exit_code(policy):
    return {'passed': 0, 'blocked': 1, 'incomplete': 2}[policy['status']]
