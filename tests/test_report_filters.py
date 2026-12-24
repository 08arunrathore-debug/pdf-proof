"""Filter tokens must not turn hostile evidence into CSS or executable HTML."""
import copy
from html.parser import HTMLParser
import json
from pathlib import Path

from pdfproof.report import render_html


class Report(HTMLParser):
    def __init__(self):super().__init__();self.cards=[];self.inputs=[]
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if tag=='article' and values.get('class')=='finding':self.cards.append(values)
        if tag=='input':self.inputs.append(values)


def fixture():
    data=json.loads((Path(__file__).resolve().parents[1]/'docs/sample-native-text.json').read_text())
    doc=data['documents'][0]
    doc['file']='synthetic-filter-controls.pdf'
    data['policy'].update(status='incomplete',blocking_findings=True)
    doc['findings']=[{'rule_id':'PRIV-TERM-001','module':'privacy','result_type':'confirmed_match',
                     'severity':'high','source':'page_text','page':1},
                    {'rule_id':'A11Y-TAGS-001','module':'accessibility','result_type':'review',
                     'severity':'medium','source':'catalog','page':None}]
    return data


def test_filters_have_native_labels_and_do_not_mutate_outcomes():
    data=fixture();before=copy.deepcopy(data);html=render_html(data)
    parsed=Report();parsed.feed(html)
    assert len(parsed.cards)==2
    fields={'document','severity','page','rule','source','type','coverage'}
    assert {i['name'].removeprefix('filter-') for i in parsed.inputs}==fields
    assert sum(i.get('value')=='all' and 'checked' in i for i in parsed.inputs)==7
    assert all(set('data-filter-'+f for f in fields)<=set(c) for c in parsed.cards)
    assert 'type="reset"' in html and ':has(' in html
    assert '<script' not in html and '<link' not in html
    assert data==before
    assert data['policy']['status']==before['policy']['status']


def test_hostile_filter_values_are_escaped_and_never_css_selectors():
    data=fixture();attack='\"><style>body{display:none}</style><script>alert(1)</script>'
    for finding in data['documents'][0]['findings']:
        finding.update(rule_id=attack,source=attack,severity=attack,result_type=attack)
    html=render_html(data)
    assert attack not in html
    assert '&lt;script&gt;' in html
    style=html.split('<style>',1)[1].split('</style>',1)[0]
    assert 'alert(1)' not in style and 'data-filter-source="1"' in style
    assert '<script' not in html


def test_filter_option_limit_keeps_all_finding_records():
    data=fixture();template=data['documents'][0]['findings'][0]
    data['documents'][0]['findings']=[dict(template,source=f'source-{i}') for i in range(300)]
    parsed=Report();html=render_html(data);parsed.feed(html)
    assert len(parsed.cards)==300
    assert sum(i.get('name')=='filter-source' for i in parsed.inputs)==257
    assert 'Only the first 256 filter values are listed' in html


def test_print_warning_is_outside_hidden_filter_panel_and_scoped_to_active_filters():
    html=render_html(fixture())
    assert '</section><p class="print-filter-warning">' in html
    assert 'This printed report is filtered.' in html
    assert 'Reset filters before printing a complete findings list.' in html
    css=html.split('<style>',1)[1].split('</style>',1)[0]
    assert '.print-filter-warning{display:none}' in css
    assert '@media print{main:has(.report-filters input[type="radio"]:checked:not([value="all"])) .print-filter-warning{display:block;' in css
    clean=json.loads((Path(__file__).resolve().parents[1]/'docs/sample-native-text.json').read_text())
    assert '<p class="print-filter-warning">' not in render_html(clean)
