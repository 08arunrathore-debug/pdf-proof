import pytest
from scripts.corpus_partitions import partition


def row(source,sha):return {'repo':source,'sha256':sha*64}

def reviewed(partition='regression',exposure='development'):
    return {'license_review':'verified licence record','near_duplicate_review':'review record',
            'reviewer':'synthetic test reviewer','reviewed_at':'2026-01-01','partition':partition,'exposure':exposure}

def labels():return [{'rule_id':'TEST-001','expected':False,'provenance':'authored control','reviewer':'synthetic test reviewer'}]


def test_unreviewed_sources_are_quarantined_not_randomly_promoted():
    result=partition([row('a','a')],{'schema_version':1})
    assert result['partition_counts']=={'quarantine':1}
    assert not result['records'][0]['eligible_for_supervised_metrics']


def test_same_source_variants_share_partition_and_group():
    result=partition([row('a','a'),row('a','b')],{'schema_version':1,'sources':{'a':reviewed()},
        'labels':{'a'*64:labels(),'b'*64:labels()}})
    assert result['partition_counts']=={'regression':2}
    assert len({r['group_id'] for r in result['records']})==1


def test_duplicate_cross_source_conflict_quarantines_whole_union():
    result=partition([row('a','a'),row('b','a'),row('b','b'),row('c','b')],{'schema_version':1,
        'sources':{'a':reviewed('calibration'),'b':reviewed('regression'),'c':reviewed('regression')},
        'labels':{'a'*64:labels(),'b'*64:labels()}})
    assert result['family_groups']==1 and result['duplicate_source_entries']==2
    assert result['partition_counts']=={'quarantine':4}
    assert {r['eligibility_reason'] for r in result['records']}=={'family_partition_conflict'}


def test_exposed_documents_cannot_be_called_independent_holdout():
    result=partition([row('a','a')],{'schema_version':1,'sources':{'a':reviewed('holdout')},'labels':{'a'*64:labels()}})
    assert result['records'][0]['eligibility_reason']=='holdout_previously_exposed'


def test_unseen_reviewed_holdout_keeps_explicit_provenance():
    result=partition([row('a','a')],{'schema_version':1,'sources':{'a':reviewed('holdout','unseen')},'labels':{'a'*64:labels()}})
    assert result['partition_counts']=={'holdout':1}


def test_missing_ground_truth_and_unknown_bool_do_not_pass():
    for value in (None,[],[{'rule_id':'TEST-001','expected':'false','provenance':'x','reviewer':'x'}]):
        result=partition([row('a','a')],{'schema_version':1,'sources':{'a':reviewed()},'labels':{'a'*64:value}})
        assert result['records'][0]['eligibility_reason']=='ground_truth_unreviewed'


def test_hash_validation_and_stable_order():
    with pytest.raises(ValueError):partition([row('a','x')],{'schema_version':1})
    rows=[row('b','b'),row('a','a')]
    a=partition(rows,{'schema_version':1});b=partition(list(reversed(rows)),{'schema_version':1})
    assert sorted(a['records'],key=lambda r:r['sha256'])==sorted(b['records'],key=lambda r:r['sha256'])
