"""Inventory runtime distributions and their supplied license-file hashes."""
import argparse
import hashlib
from importlib.metadata import distribution
import json
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    queue, seen, records = ['pdf-proof-spike'], set(), []
    while queue:
        name = canonicalize_name(queue.pop())
        if name in seen:
            continue
        seen.add(name)
        package = distribution(name)
        licenses = []
        for file in package.files or []:
            # Only upstream dist-info notices, not arbitrary source or cache files.
            if '.dist-info/licenses/' in str(file).replace('\\', '/'):
                licenses.append({'file': str(file).replace('\\', '/').split('.dist-info/licenses/', 1)[1],
                                 'sha256': hashlib.sha256(package.locate_file(file).read_bytes()).hexdigest()})
        dependencies = []
        for requirement in package.requires or []:
            item = Requirement(requirement)
            if item.marker is None or item.marker.evaluate({'extra': ''}):
                dependencies.append(str(item))
                queue.append(item.name)
        records.append({'name': package.metadata['Name'], 'version': package.version,
                        'license_metadata': package.metadata.get('License-Expression') or package.metadata.get('License') or 'not declared',
                        'license_files': sorted(licenses, key=lambda f: f['file']),
                        'runtime_requirements': sorted(dependencies)})
    result = {'scope': 'installed Python runtime distribution notices; not a legal compliance certification',
              'packages': sorted(records, key=lambda p: p['name'].lower()),
              'limitations': ['Native bundled components must be checked against upstream wheel notices.',
                  'Optional veraPDF and Java are separate installations and are not inventoried here.',
                  'The project LICENSE is PolyForm Noncommercial 1.0.0; no commercial license is granted by this inventory.',
                  'This describes the current environment, not every OS wheel or a future standalone installer.']}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(f'Inventoried {len(records)} runtime distributions without recording local installation paths.')


if __name__ == '__main__':
    main()
