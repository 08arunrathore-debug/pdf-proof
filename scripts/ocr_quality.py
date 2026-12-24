"""Versioned authored OCR stress evaluation; never accepts customer documents."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import subprocess
import tempfile
import time

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, __version__ as pillow_version

try:
    import psutil
except ImportError:
    psutil = None

from scripts.benchmark_ocr import distance, normalized

VERSION = 'authored-ocr-stress-v1'
VARIANTS = ('clean', 'low-resolution', 'high-resolution', 'rotate-90', 'skew-3',
            'noise', 'blur', 'low-contrast', 'columns', 'table', 'receipt', 'repeated')
MAX_OUTPUT = 8 * 1024 * 1024


def metrics(expected, observed, phrases):
    """Exact case-sensitive phrase occurrences, whitespace-collapsed CER/WER.

    Phrase TP is capped at truth frequency; hallucinated duplicates are FP.
    Empty denominators stay null, rather than manufacturing perfect scores.
    """
    expected, observed = normalized(expected), normalized(observed)
    terms = sorted(set(normalized(p) for p in phrases))
    if any(not p for p in terms):
        raise ValueError('empty benchmark phrase')
    tp = fp = fn = 0
    for term in terms:
        truth, actual = expected.count(term), observed.count(term)
        tp += min(truth, actual)
        fp += max(0, actual-truth)
        fn += max(0, truth-actual)
    words = expected.split()
    ce, we = distance(expected, observed), distance(words, observed.split())
    return {'reference_characters':len(expected), 'character_edits':ce,
            'character_error_rate':ce/len(expected) if expected else None,
            'reference_words':len(words), 'word_edits':we,
            'word_error_rate':we/len(words) if words else None,
            'true_positive_occurrences':tp, 'false_positive_occurrences':fp,
            'false_negative_occurrences':fn,
            'term_precision':tp/(tp+fp) if tp+fp else None,
            'term_recall':tp/(tp+fn) if tp+fn else None}


def transform(image, variant):
    image = image.convert('L')
    if variant == 'clean': return image.copy()
    if variant == 'low-resolution': return image.resize((400,125), Image.Resampling.LANCZOS)
    if variant == 'high-resolution': return image.resize((2400,750), Image.Resampling.LANCZOS)
    if variant == 'rotate-90': return image.transpose(Image.Transpose.ROTATE_90)
    if variant == 'skew-3': return image.rotate(3, expand=True, fillcolor=255)
    if variant == 'blur': return image.filter(ImageFilter.GaussianBlur(2))
    if variant == 'low-contrast': return ImageEnhance.Contrast(image).enhance(.15)
    if variant == 'noise':
        rng = random.Random(7294)
        data = bytes(max(0,min(255,p+rng.randint(-65,65))) for p in image.tobytes())
        return Image.frombytes('L',image.size,data)
    if variant == 'columns':
        output=Image.new('L',(3300,500),255);output.paste(image,(0,0));output.paste(image,(1700,0));return output
    if variant == 'table':
        from PIL import ImageDraw
        output=image.copy();draw=ImageDraw.Draw(output)
        for y in (15,155,295,440):draw.line((20,y,1550,y),fill=0,width=2)
        for x in (20,1550):draw.line((x,15,x,440),fill=0,width=2)
        return output
    if variant == 'receipt': return image.resize((800,500),Image.Resampling.LANCZOS)
    if variant == 'repeated':
        output=Image.new('L',(1600,1000),255);output.paste(image,(0,0));output.paste(image,(0,500));return output
    raise ValueError('unknown variant')


def cases(root):
    """All derivatives stay in the same development group as their source."""
    bases=[]
    for language,name in [('eng','english'),('hin','hindi')]:
        path=root/'tests/fixtures'/f'ocr-{name}.png'
        truth=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if not truth.get('synthetic') or digest != truth['image_sha256']:
            raise ValueError('authored source hash/provenance mismatch')
        with Image.open(path) as source:image=source.convert('L')
        bases.append((language,image,truth['text'],digest))
    for language,image,phrases,digest in bases:
        for variant in VARIANTS:
            repetitions=2 if variant in ('columns','repeated') else 1
            yield {'id':language+'-'+variant,'language':language,'group':digest,
                   'partition':'development','variant':variant,'image':transform(image,variant),
                   'expected':' '.join(phrases*repetitions),'phrases':phrases+['ABSENT-CANARY-7395']}
    yield {'id':'blank-negative','language':'eng+hin','group':'authored-blank-v1',
           'partition':'development','variant':'blank','image':Image.new('L',(1600,500),255),
           'expected':'','phrases':[p for b in bases for p in b[2]]+['ABSENT-CANARY-7395']}
    english,hindi=bases
    mixed=Image.new('L',(1600,1000),255)
    mixed.paste(english[1],(0,0));mixed.paste(hindi[1],(0,500))
    yield {'id':'mixed-clean','language':'eng+hin','group':'+'.join(b[3] for b in bases),
           'partition':'development','variant':'mixed-clean','image':mixed,
           'expected':' '.join(english[2]+hindi[2]),
           'phrases':english[2]+hindi[2]+['ABSENT-CANARY-7395']}


def recognize(command, timeout, output):
    started=time.perf_counter();peak=None;status='completed'
    try:
        with output.open('wb') as stream:
            process=subprocess.Popen(command,stdout=stream,stderr=subprocess.DEVNULL)
            try:
                while process.poll() is None:
                    if psutil is not None:
                        try:
                            parent=psutil.Process(process.pid)
                            rss=sum(p.memory_info().rss for p in [parent]+parent.children(recursive=True))
                            peak=max(peak or 0,rss)
                        except (psutil.NoSuchProcess,psutil.AccessDenied): pass
                    if time.perf_counter()-started>timeout:
                        status='timeout';break
                    if output.stat().st_size>MAX_OUTPUT:
                        status='output_limit';break
                    time.sleep(.02)
                if status!='completed': process.kill()
                process.wait(timeout=5)
            finally:
                if process.poll() is None:
                    process.kill();process.wait()
        if status=='completed' and process.returncode:status='execution_failed'
        if output.stat().st_size>MAX_OUTPUT:status='output_limit'
        text=output.read_text(encoding='utf-8') if status=='completed' else ''
    except FileNotFoundError:status='executable_unavailable';text=''
    except (OSError,UnicodeError):status='output_unresolved';text=''
    return text, {'status':status,'duration_seconds':time.perf_counter()-started,
                  'sampled_peak_rss_bytes':peak,
                  'memory_method':'20ms sampled process-tree RSS; not guaranteed peak' if peak is not None else 'unavailable'}


def evaluate(root, executable, data, timeout=30):
    model_lock=json.loads((root/'tests/corpus/ocr-models.json').read_text())
    models={}
    for row in model_lock['models']:
        digest=hashlib.sha256((data/(row['language']+'.traineddata')).read_bytes()).hexdigest()
        if digest!=row['sha256']:raise ValueError('model hash mismatch')
        models[row['language']]=digest
    version=subprocess.run([str(executable),'--version'],capture_output=True,timeout=10,check=True).stdout.decode().splitlines()[0]
    rows=[]
    with tempfile.TemporaryDirectory(prefix='pdfproof-ocr-benchmark-') as directory:
        directory=Path(directory)
        for case in cases(root):
            image=directory/'source.png';case['image'].save(image)
            digest=hashlib.sha256(image.read_bytes()).hexdigest()
            for psm in (3,6):
                for preprocessing in ('none','autocontrast'):
                    prepared=directory/'prepared.png'
                    selected=case['image'] if preprocessing=='none' else ImageOps.autocontrast(case['image'])
                    selected.save(prepared)
                    text,execution=recognize([str(executable),str(prepared),'stdout','--oem','1',
                        '--psm',str(psm),'-l',case['language'],'--tessdata-dir',str(data)],timeout,directory/'recognized.txt')
                    rows.append({k:v for k,v in case.items() if k not in ('image','expected','phrases')}|
                                {'image_sha256':digest,'psm':psm,'preprocessing':preprocessing,
                                 'prepared_image_sha256':hashlib.sha256(prepared.read_bytes()).hexdigest(),
                                 'execution':execution,'metrics':metrics(case['expected'],text,case['phrases'])})
    return {'corpus_version':VERSION,'scope':'Authored development stress controls only; no holdout or real-world accuracy claim',
            'normalization':'collapse whitespace; case/punctuation preserved; Unicode code-point CER',
            'failure_policy':'Failed executions scored as empty output; execution statuses remain separate',
            'tesseract_version':version,'pillow_version':pillow_version,'model_revision':model_lock['revision'],
            'model_sha256':models,'results':rows}



def summarize(rows):
    groups = {}
    for row in rows:
        key = f"psm-{row['psm']}/{row['preprocessing']}"
        groups.setdefault(key, []).append(row)
    output = {}
    for key, records in groups.items():
        totals = {name: sum(r['metrics'][name] for r in records) for name in (
            'reference_characters', 'character_edits', 'reference_words', 'word_edits',
            'true_positive_occurrences', 'false_positive_occurrences', 'false_negative_occurrences')}
        tp, fp, fn = (totals[n] for n in ('true_positive_occurrences', 'false_positive_occurrences', 'false_negative_occurrences'))
        output[key] = totals | {
            'cases': len(records),
            'failed_executions': sum(r['execution']['status'] != 'completed' for r in records),
            'term_precision': tp/(tp+fp) if tp+fp else None,
            'term_recall': tp/(tp+fn) if tp+fn else None,
            'character_error_rate': totals['character_edits']/totals['reference_characters'] if totals['reference_characters'] else None,
            'word_error_rate': totals['word_edits']/totals['reference_words'] if totals['reference_words'] else None,
            'total_duration_seconds': sum(r['execution']['duration_seconds'] for r in records),
            'maximum_sampled_rss_bytes': max((r['execution']['sampled_peak_rss_bytes'] or 0 for r in records), default=0) or None}
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ocr',type=Path,required=True);parser.add_argument('--data',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--timeout',type=float,default=30)
    args=parser.parse_args()
    if not 0<args.timeout<=120:parser.error('timeout must be > 0 and <= 120 seconds')
    result=evaluate(Path(__file__).resolve().parents[1],args.ocr.resolve(),args.data.resolve(),args.timeout)
    result['summary'] = summarize(result['results'])
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print('Authored OCR stress results written; no transcript exported.')
    return 2 if any(r['execution']['status']!='completed' for r in result['results']) else 0

if __name__=='__main__':raise SystemExit(main())
