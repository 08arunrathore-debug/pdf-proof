"""Release policy: incomplete coverage takes precedence over findings."""
LEVELS = {'info': 0, 'low': 1, 'medium': 2, 'high': 3, 'critical': 4}


def coverage_complete(record):
    """Fail closed on unknown states and contradictory stage evidence.

    Legacy reports identify exclusions by reason. New contracts can declare
    ``required_stages`` explicitly; a missing required result is incomplete.
    """
    if record.get('status') in ('skipped', 'not_requested'):
        return record.get('reason') == 'not_requested'
    if record.get('status') != 'completed':
        return False
    stages = record.get('stages', {})
    required = record.get('required_stages')
    if required is not None:
        return all(name in stages and stages[name].get('status') == 'completed'
                   for name in required)
    return all(stage.get('status') == 'completed' or
               (stage.get('status') == 'skipped' and
                stage.get('reason') in ('outside_selected_scope', 'not_requested'))
               for stage in stages.values())


def evaluate(documents, threshold='high'):
    if threshold not in LEVELS:
        raise ValueError('invalid severity threshold')
    incomplete = any(not document.get('coverage') or
                     any(not coverage_complete(record)
                         for record in document.get('coverage', {}).values())
                     for document in documents)
    # Review items remain human decisions; confirmed matches and validator rules can block.
    blocked = any((f.get('result_type') == 'confirmed_match' or f.get('source') == 'verapdf')
                  and document.get('coverage', {}).get(f.get('module'), {}).get('reason') != 'not_requested'
                  and LEVELS.get(f.get('severity'), -1) >= LEVELS[threshold]
                  for document in documents for f in document['findings'])
    return {'status': 'incomplete' if incomplete else ('blocked' if blocked else 'passed'),
            'blocking_findings': blocked, 'threshold': threshold}


def exit_code(policy):
    return {'passed': 0, 'blocked': 1, 'incomplete': 2}[policy['status']]
