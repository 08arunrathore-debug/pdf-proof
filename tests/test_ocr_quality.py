"""Ground-truth metrics and bounded failure controls for the OCR evaluation."""
import hashlib
from pathlib import Path
import sys

import pytest

from scripts.ocr_quality import cases, metrics, recognize


def test_occurrence_scores_cap_duplicates_and_count_missing_terms():
    result=metrics('Alpha Alpha Beta','Alpha Alpha Alpha Wrong',['Alpha','Beta','Wrong','Alpha'])
    assert result['true_positive_occurrences']==2
    assert result['false_positive_occurrences']==2
    assert result['false_negative_occurrences']==1
    assert result['term_precision']==.5
    assert result['term_recall']==pytest.approx(2/3)
    assert result['word_edits']==2
    assert result['word_error_rate']==pytest.approx(2/3)


def test_empty_denominators_and_hallucinations_are_not_perfect_scores():
    result=metrics('','fake',['fake'])
    assert result['character_error_rate'] is None
    assert result['word_error_rate'] is None
    assert result['term_recall'] is None
    assert result['term_precision']==0
    assert metrics('Abc','abc',['Abc'])['term_recall']==0


def test_unicode_and_whitespace_policy_is_explicit():
    assert metrics('भारत सरकार','भारत\n सरकार',['भारत सरकार'])['character_error_rate']==0
    assert metrics('one two','one',['two'])['false_negative_occurrences']==1
    assert metrics('one','one two three',['one'])['word_error_rate']==2


def test_failed_execution_becomes_missed_occurrences_not_success(tmp_path):
    text,execution=recognize([sys.executable,'-c','raise SystemExit(7)'],2,tmp_path/'out.txt')
    assert execution['status']=='execution_failed' and text==''
    assert metrics('ABC ABC',text,['ABC'])['false_negative_occurrences']==2


def test_timeout_is_distinguishable_and_bounded(tmp_path):
    text,execution=recognize([sys.executable,'-c','import time; time.sleep(20)'],.05,tmp_path/'out.txt')
    assert execution['status']=='timeout' and text==''
    assert execution['duration_seconds']<5


def test_missing_executable_is_distinguishable(tmp_path):
    text,execution=recognize([str(tmp_path/'missing')],1,tmp_path/'out.txt')
    assert execution['status']=='executable_unavailable' and text==''


def test_invalid_utf8_is_not_scored_as_success(tmp_path):
    text,execution=recognize([sys.executable,'-c',"import sys;sys.stdout.buffer.write(b'\\xff')"],2,tmp_path/'out.txt')
    assert execution['status']=='output_unresolved' and text==''


def test_output_limit_does_not_load_unbounded_transcript(tmp_path,monkeypatch):
    import scripts.ocr_quality as quality
    monkeypatch.setattr(quality,'MAX_OUTPUT',1024)
    text,execution=recognize([sys.executable,'-c',"print('X'*2000)"],2,tmp_path/'out.txt')
    assert execution['status']=='output_limit' and text==''


def test_authored_derivatives_are_reproducible_and_not_holdout():
    root=Path(__file__).resolve().parents[1]
    first=list(cases(root));second=list(cases(root))
    assert len(first)==26
    assert {c['partition'] for c in first}=={'development'}
    assert len({c['id'] for c in first})==26
    assert all(a['image'].tobytes()==b['image'].tobytes() for a,b in zip(first,second))
    repeated=next(c for c in first if c['id']=='eng-repeated')
    assert repeated['expected'].count('Invoice 7294')==2
    assert len({c['group'] for c in first if c['language']=='eng'})==1


def test_orientation_candidates_are_deduplicated_and_masked(tmp_path,monkeypatch):
    import json
    import subprocess
    from pdfproof.ocr import inspect_ocr
    def run(command,**kwargs):
        if command[0]=='renderer':
            Path(command[-1]+'.pgm').write_bytes(b'P5\n2 1\n255\n\xff\xff')
        else:
            kwargs['stdout'].write(b'PRIVATE PRIVATE' if command[1].endswith('page.pgm') else b'PRIVATE PRIVATE PRIVATE')
        return subprocess.CompletedProcess(command,0)
    monkeypatch.setattr('pdfproof.ocr.subprocess.run',run)
    stage,findings=inspect_ocr(tmp_path/'source.pdf',1,['PRIVATE'],'exact','ocr',renderer='renderer',orientations='quarter-turns')
    assert stage['status']=='partial' and stage['pages_inspected']==1
    assert len(findings)==1 and findings[0]['count']==3
    assert findings[0]['rotation_candidates_degrees']==[0,90,180,270]
    assert 'PRIVATE' not in json.dumps([stage,findings])


def test_orientation_failure_retains_prior_review_item(tmp_path,monkeypatch):
    import subprocess
    from pdfproof.ocr import inspect_ocr
    calls=0
    def run(command,**kwargs):
        nonlocal calls
        if command[0]=='renderer':
            Path(command[-1]+'.pgm').write_bytes(b'P5\n2 1\n255\n\xff\xff')
        else:
            calls+=1
            if calls==2:raise subprocess.TimeoutExpired(command,1)
            kwargs['stdout'].write(b'PRIVATE')
        return subprocess.CompletedProcess(command,0)
    monkeypatch.setattr('pdfproof.ocr.subprocess.run',run)
    stage,findings=inspect_ocr(tmp_path/'source.pdf',1,['PRIVATE'],'exact','ocr',renderer='renderer',orientations='quarter-turns')
    assert stage['reason']=='ocr_timeout' and stage['pages_inspected']==0
    assert len(findings)==1 and findings[0]['count']==1


@pytest.mark.parametrize('save_failure', [False, True])
def test_rotation_closes_owned_image_stream_before_cleanup(tmp_path, monkeypatch, save_failure):
    import subprocess
    import tempfile
    from PIL import Image
    from pdfproof.ocr import inspect_ocr

    streams = []
    image_open = Image.open
    temporary_directory = tempfile.TemporaryDirectory

    def tracked_open(source, *args, **kwargs):
        # A path lets the decoder retain ownership of an open backing file.
        assert hasattr(source, 'read')
        streams.append(source)
        return image_open(source, *args, **kwargs)

    class StrictCleanup(temporary_directory):
        def __exit__(self, *args):
            assert streams and all(stream.closed for stream in streams)
            return super().__exit__(*args)

    def run(command, **kwargs):
        if command[0] == 'renderer':
            Path(command[-1] + '.pgm').write_bytes(b'P5\n2 1\n255\n\xff\xff')
        else:
            assert all(stream.closed for stream in streams)
            kwargs['stdout'].write(b'PRIVATE')
        return subprocess.CompletedProcess(command, 0)

    def failed_save(*args, **kwargs):
        raise OSError('synthetic save failure')

    monkeypatch.setattr(Image, 'open', tracked_open)
    monkeypatch.setattr('pdfproof.ocr.tempfile.TemporaryDirectory', StrictCleanup)
    monkeypatch.setattr('pdfproof.ocr.subprocess.run', run)
    if save_failure:
        monkeypatch.setattr(Image.Image, 'save', failed_save)
    stage, findings = inspect_ocr(
        tmp_path / 'source.pdf', 1, ['PRIVATE'], 'exact', 'ocr',
        renderer='renderer', orientations='quarter-turns')
    assert len(streams) == (1 if save_failure else 3)
    assert stage['reason'] == ('ocr_output_unresolved' if save_failure else 'rendered_pages_ocr_only')
    assert stage['pages_inspected'] == (0 if save_failure else 1)
    assert len(findings) == 1  # Earlier upright findings survive a later failure.
