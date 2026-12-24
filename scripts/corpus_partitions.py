"""Partition reviewed corpus families; quarantine unlabelled/unlicensed records.

Reads locked metadata only, never PDF contents. Conservative source families
keep near-identical variants together; identical SHA-256 values join families
across sources. This does not independently discover all near-duplicates.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

PARTITIONS = {'development','regression','calibration','holdout'}

def declared(value):
    return isinstance(value,str) and bool(value.strip())


def partition(sources, review):
    if not isinstance(sources,list) or not 1 <= len(sources) <= 100000:
        raise ValueError('source count/type invalid')
    if not isinstance(review,dict) or review.get('schema_version') != 1:
        raise ValueError('review schema incompatible')
    families = review.get('sources',{})
    labels = review.get('labels',{})
    if not isinstance(families,dict) or not isinstance(labels,dict):
        raise ValueError('review mappings invalid')
    parent = {}
    def find(value):
        parent.setdefault(value,value)
        while parent[value]!=value:
            parent[value]=parent[parent[value]];value=parent[value]
        return value
    def join(a,b):
        a,b=find(a),find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    hashes={};normalized=[]
    for row in sources:
        if not isinstance(row,dict):raise ValueError('source record invalid')
        sha=row.get('sha256','');source=row.get('repo','')
        if not isinstance(sha,str) or not re.fullmatch('[0-9a-f]{64}',sha) or not isinstance(source,str) or not source:
            raise ValueError('invalid source identity')
        find(source)
        if sha in hashes:join(source,hashes[sha])
        hashes[sha]=source
        normalized.append((sha,source))
    members={};group_hashes={}
    for sha,source in normalized:
        group=find(source)
        members.setdefault(group,set()).add(source)
        group_hashes.setdefault(group,set()).add(sha)
    decisions={}
    for group,names in members.items():
        records=[families.get(name,{}) for name in names]
        if any(not isinstance(r,dict) for r in records):raise ValueError('source review invalid')
        requested={r.get('partition') for r in records}
        reason=None
        if any(not declared(r.get('license_review')) for r in records):reason='license_review_missing'
        elif any(not declared(r.get('near_duplicate_review')) for r in records):reason='near_duplicate_review_missing'
        elif any(not declared(r.get('reviewer')) or not declared(r.get('reviewed_at')) for r in records):reason='review_provenance_missing'
        elif any(r.get('exposure') not in ('unseen','development','evaluated') for r in records):reason='exposure_history_missing'
        elif len(requested)!=1 or not requested<=PARTITIONS:reason='family_partition_conflict'
        elif requested=={'holdout'} and any(r.get('exposure')!='unseen' for r in records):reason='holdout_previously_exposed'
        relevant=group_hashes[group]
        if reason is None and any(not valid_labels(labels.get(sha)) for sha in relevant):reason='ground_truth_unreviewed'
        identity=hashlib.sha256(json.dumps(sorted(names)).encode()).hexdigest()
        decisions[group]={'group_id':identity,'partition':'quarantine' if reason else next(iter(requested)),
                          'eligibility_reason':reason or 'reviewed_family_assignment',
                          'eligible_for_supervised_metrics':reason is None}
    rows=[{'sha256':sha,'source':source,**decisions[find(source)]} for sha,source in normalized]
    counts=Counter(r['partition'] for r in rows)
    unique=len(hashes)
    return {'schema_version':1,'scope':'Declared metadata and review contract; PDF bytes not read or verified',
            'grouping':'whole source family plus transitive exact-hash unions; reviewer must resolve cross-source near-duplicates',
            'entries':len(rows),'unique_declared_hashes':unique,'duplicate_source_entries':len(rows)-unique,
            'family_groups':len(members),'partition_counts':dict(counts),'records':rows}


def valid_labels(labels):
    if not isinstance(labels,list) or not labels:
        return False
    rules=set()
    for r in labels:
        if (not isinstance(r,dict) or not declared(r.get('rule_id'))
                or type(r.get('expected')) is not bool
                or not declared(r.get('provenance')) or not declared(r.get('reviewer'))):
            return False
        rule=r['rule_id'].strip()
        # One reviewed outcome per rule: duplicate or conflicting labels
        # cannot silently qualify a family for independent metrics.
        if rule in rules:
            return False
        rules.add(rule)
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources',type=Path);parser.add_argument('--review',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    try:
        if any(args.out.resolve()==p.resolve() or
               (args.out.exists() and p.exists() and args.out.samefile(p))
               for p in (args.sources,args.review)):
            parser.error('output would overwrite input')
        if max(args.sources.stat().st_size,args.review.stat().st_size)>16*1024*1024:raise ValueError('metadata size limit')
        result=partition(json.loads(args.sources.read_text()),json.loads(args.review.read_text()))
    except (ValueError,TypeError,KeyError,OSError):parser.exit(2,'Corpus metadata/review invalid; no partition published.\n')
    result['sources_manifest_sha256']=hashlib.sha256(args.sources.read_bytes()).hexdigest()
    result['review_manifest_sha256']=hashlib.sha256(args.review.read_bytes()).hexdigest()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
    print('Partition inventory written; quarantined records cannot establish accuracy.')
    return 2 if result['partition_counts'].get('quarantine') else 0

if __name__=='__main__':raise SystemExit(main())
