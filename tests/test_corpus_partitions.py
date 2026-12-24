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


@pytest.mark.parametrize('duplicate_expected', [False, True])
def test_duplicate_rule_labels_quarantine_even_if_outcomes_agree(duplicate_expected):
    first=labels()[0]
    other={**first,'expected':duplicate_expected}
    result=partition([row('a','a')],{'schema_version':1,'sources':{'a':reviewed('holdout','unseen')},
        'labels':{'a'*64:[first,other]}})
    assert result['partition_counts']=={'quarantine':1}
    assert result['records'][0]['eligibility_reason']=='ground_truth_unreviewed'
    assert not result['records'][0]['eligible_for_supervised_metrics']


def test_distinct_reviewed_rules_remain_eligible_and_blank_rule_fails():
    first=labels()[0]
    reviewed_source={'a':reviewed('holdout','unseen')}
    for rule,expected in [('TEST-002',{'holdout':1}),('   ',{'quarantine':1}),(' TEST-001 ',{'quarantine':1})]:
        result=partition([row('a','a')],{'schema_version':1,'sources':reviewed_source,
            'labels':{'a'*64:[first,{**first,'rule_id':rule}]}})
        assert result['partition_counts']==expected


@pytest.mark.parametrize('aliased_input',['sources','review'])
def test_cli_rejects_hardlinked_output_without_overwriting_input(tmp_path,monkeypatch,aliased_input):
    import json
    import os
    from scripts.corpus_partitions import main
    sources=tmp_path/'sources.json';review=tmp_path/'review.json';out=tmp_path/'out.json'
    sources.write_text(json.dumps([row('a','a')]))
    review.write_text(json.dumps({'schema_version':1,'sources':{'a':reviewed()},
        'labels':{'a'*64:labels()}}))
    before=(sources.read_bytes(),review.read_bytes())
    os.link(sources if aliased_input=='sources' else review,out)
    monkeypatch.setattr('sys.argv',['corpus_partitions',str(sources),'--review',str(review),'--out',str(out)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code==2
    assert (sources.read_bytes(),review.read_bytes())==before
