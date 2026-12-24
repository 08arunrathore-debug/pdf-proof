"""Chromium workflow controls on synthetic files; no customer data or network.

Run explicitly after installing the [browser] extra and Chromium. The ordinary
pytest suite remains browser-independent. Cancellation uses one declared slow
worker control; all outcome/report assertions use the real installed CLI.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

import pikepdf
from playwright.sync_api import expect, sync_playwright

from pdfproof import web
from pdfproof.report import render_html
from spike.fixtures import SECRET


def image_only(path):
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(100, 100))
        image = pdf.make_stream(b'\x00\x00\x00')
        image.Type = pikepdf.Name.XObject
        image.Subtype = pikepdf.Name.Image
        image.Width = image.Height = 1
        image.ColorSpace = pikepdf.Name.DeviceRGB
        image.BitsPerComponent = 8
        page.obj.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im=image))
        page.obj.Contents = pdf.make_stream(b'q 100 0 0 100 0 0 cm /Im Do Q')
        pdf.save(path)


def exercise(browser, origin, work, viewport):
    context = browser.new_context(viewport=viewport, accept_downloads=True, reduced_motion='reduce')
    external, errors = [], []
    def route(request_route):
        if request_route.request.url.startswith(origin + '/'):
            request_route.continue_()
        else:
            external.append(request_route.request.url)
            request_route.abort()
    context.route('**/*', route)
    page = context.new_page()
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(origin + '/')
    expect(page.locator('#profile-help')).not_to_be_empty()
    page.locator('#profile').select_option('native-text')
    page.locator('#profile').focus()
    page.keyboard.press('Tab')
    expect(page.locator('#terms')).to_be_focused()
    page.locator('#candidate').set_input_files([work / name for name in ('approved.pdf', 'defective.pdf', 'image-only.pdf', 'broken.pdf')])
    page.get_by_label('Sensitive terms', exact=False).fill(SECRET)
    page.get_by_role('button', name='Run check').click()
    expect(page.locator('#result-summary')).to_contain_text('Batch exit 2', timeout=30000)
    items = page.locator('#batch-results > li')
    assert [items.nth(i).get_attribute('data-outcome') for i in range(4)] == ['clear', 'blocked', 'incomplete', 'failed']
    expect(page.locator('#terms')).to_have_value('')
    expect(page.locator('#scan-result')).to_be_focused()
    page.get_by_label('Show documents').select_option('blocked')
    assert page.locator('#batch-results > li:visible').count() == 1
    blocked = page.locator('#batch-results > li:visible')
    with page.expect_popup() as popup:
        blocked.get_by_role('link', name='Open report in new tab').click()
    report_page = popup.value
    report_page.wait_for_load_state()
    assert 'PDF Proof' in report_page.title()
    assert SECRET not in report_page.content()
    report_page.close()
    for label, extension in [('Download JSON', 'json'), ('Download HTML', 'html')]:
        with page.expect_download() as download_info:
            blocked.get_by_role('link', name=label).click()
        download = download_info.value
        output = work / f'download-{viewport["width"]}.{extension}'
        download.save_as(output)
        text = output.read_text(encoding='utf-8')
        assert SECRET not in text and 'defective.pdf' not in text
        if extension == 'json':
            data = json.loads(text)
            assert data['schema_version'] == '0.2'
            assert data['documents'][0]['inspection']['profile'] == 'native-text'
            assert data['policy']['status'] == 'blocked'
    # Rerun a corrected selection using drag/drop browser events.
    content = list((work / 'corrected.pdf').read_bytes())
    page.locator('#drop-zone').evaluate("""(node, bytes) => {
      const transfer = new DataTransfer();
      transfer.items.add(new File([new Uint8Array(bytes)], 'corrected.pdf', {type:'application/pdf'}));
      node.dispatchEvent(new DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer:transfer}));
    }""", content)
    page.locator('#terms').fill(SECRET)
    page.get_by_role('button', name='Run check').click()
    expect(page.locator('#result-summary')).to_contain_text('Batch exit 0', timeout=30000)
    # A controlled slow worker makes cancellation deterministic without a large
    # unbounded PDF. The retry of the same valid PDF executes the real CLI.
    page.locator('#candidate').set_input_files([work / 'slow.pdf', work / 'corrected.pdf'])
    page.locator('#terms').fill(SECRET)
    page.get_by_role('button', name='Run check').click()
    expect(page.locator('#batch-results li[data-outcome=running]')).to_have_count(1)
    # The marker is created by the actual child process, not an assumed delay.
    marker = work / f'slow-{viewport["width"]}.ready'
    deadline = time.monotonic() + 10
    while not marker.exists() and time.monotonic() < deadline:
        page.wait_for_timeout(25)
    assert marker.exists(), 'Controlled child process did not start'
    page.get_by_role('button', name='Cancel remaining checks').click()
    expect(page.locator('#progress')).to_contain_text('Batch stopped', timeout=20000)
    expect(page.locator('#batch-results li[data-outcome=cancelled]')).to_have_count(2)
    assert page.locator('#batch-results a').count() == 0
    page.get_by_role('button', name='Retry failed or cancelled files').click()
    expect(page.locator('#scan-error')).to_contain_text('Re-enter terms')
    page.locator('#terms').fill(SECRET)
    page.get_by_role('button', name='Retry failed or cancelled files').click()
    expect(page.locator('#result-summary')).to_contain_text('Batch exit 0', timeout=30000)
    expect(page.locator('#batch-results li[data-outcome=clear]')).to_have_count(2)
    page.get_by_label('Higher contrast', exact=True).check()
    page.get_by_label('Larger text', exact=True).check()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow'
    page.emulate_media(forced_colors='active')
    assert page.locator('#candidate').is_visible()
    page.emulate_media(forced_colors='none')
    page.get_by_role('button', name='Clear selected files').click()
    expect(page.locator('#selection-summary')).to_have_text('No PDFs selected.')
    assert not external and not errors, (external, errors)
    context.close()
    return {'viewport': viewport, 'outcomes': ['clear', 'blocked', 'incomplete', 'failed'],
            'keyboard_focus': True, 'outcome_filter': True, 'masked_json_and_html_downloads': True,
            'drag_drop_rerun': True, 'controlled_worker_cancellation_and_retry': True,
            'large_text_no_overflow': True, 'forced_colors_controls_visible': True,
            'external_requests': len(external), 'javascript_errors': len(errors)}



def exercise_report_filters(browser, root, viewport):
    """Exercise offline display filters and the filtered-print warning."""
    data = json.loads((root / 'docs/sample-native-text.json').read_text(encoding='utf-8'))
    doc = data['documents'][0]
    doc['file'] = 'synthetic-filter-controls.pdf'
    doc['findings'] = [
        {'rule_id': 'PRIV-TERM-001', 'module': 'privacy',
         'result_type': 'confirmed_match', 'severity': 'high',
         'source': 'page_text', 'page': 1},
        {'rule_id': 'A11Y-TAGS-001', 'module': 'accessibility',
         'result_type': 'review', 'severity': 'medium',
         'source': 'catalog', 'page': None},
    ]
    data['policy'].update(status='incomplete', blocking_findings=True)
    context = browser.new_context(viewport=viewport, offline=True, reduced_motion='reduce')
    try:
        page = context.new_page()
        requests, errors = [], []
        page.on('request', lambda request: requests.append(request.url))
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.set_content(render_html(data), wait_until='domcontentloaded')
        visible = page.locator('.finding:visible')
        warning = page.locator('.print-filter-warning')
        policy = page.locator('.policy')
        totals = page.get_by_role('group', name='Findings: 2.')
        expect(visible).to_have_count(2)
        expect(warning).not_to_be_visible()

        # Native keyboard interaction stays usable at both viewport sizes.
        source = page.get_by_text('Source', exact=True).and_(page.locator('summary'))
        source.focus()
        page.keyboard.press('Space')
        page.get_by_label('catalog', exact=True).focus()
        page.keyboard.press('Space')
        expect(visible).to_have_count(1)
        severity = page.get_by_text('Severity', exact=True).and_(page.locator('summary'))
        severity.focus()
        page.keyboard.press('Space')
        page.get_by_label('high', exact=True).focus()
        page.keyboard.press('Space')
        expect(visible).to_have_count(0)
        expect(policy).to_have_attribute('data-policy', 'incomplete')
        expect(totals).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        expect(warning).not_to_be_visible()

        # The controls are hidden in print, but active filtering must be
        # disclosed on the printed report itself.
        page.emulate_media(media='print')
        expect(page.locator('.report-filters')).not_to_be_visible()
        expect(warning).to_be_visible()
        expect(visible).to_have_count(0)
        expect(policy).to_have_attribute('data-policy', 'incomplete')
        expect(totals).to_be_visible()

        page.emulate_media(media='screen')
        page.get_by_role('button', name='Reset filters').focus()
        page.keyboard.press('Enter')
        expect(visible).to_have_count(2)
        page.emulate_media(media='print')
        expect(warning).not_to_be_visible()
        expect(visible).to_have_count(2)
        expect(policy).to_have_attribute('data-policy', 'incomplete')
        expect(totals).to_be_visible()
        assert not requests and not errors, (requests, errors)
        return {'viewport': viewport, 'source_and_severity_intersection': True,
                'reset_restores_all': True, 'filtered_print_warning': True,
                'unfiltered_print_no_warning': True, 'release_policy_unchanged': True,
                'external_requests': len(requests), 'javascript_errors': len(errors)}
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='pdfproof-browser-controls-') as temporary:
        work = Path(temporary)
        assets = work / 'ui'
        web.prepare_demo(root / 'pdfproof' / 'ui', assets)
        for name in ('approved.pdf', 'defective.pdf', 'corrected.pdf'):
            (work / name).write_bytes((assets / name).read_bytes())
        image_only(work / 'image-only.pdf')
        (work / 'broken.pdf').write_bytes(b'not a PDF')
        (work / 'slow.pdf').write_bytes((work / 'approved.pdf').read_bytes() + b'\n% SYNTHETIC SLOW WORKER CONTROL\n')
        originals = {name: hashlib.sha256((work / name).read_bytes()).hexdigest()
                     for name in ('approved.pdf', 'defective.pdf', 'corrected.pdf', 'image-only.pdf', 'broken.pdf', 'slow.pdf')}
        reports = work / 'reports'
        reports.mkdir()
        real_run = web.run_check
        pending_slow = [1200, 390]
        def controlled_run(payload, output, **options):
            if pending_slow and base64.b64decode(payload.get('pdf', '')) == (work / 'slow.pdf').read_bytes():
                width = pending_slow.pop(0)
                with tempfile.TemporaryDirectory(prefix='private-control-', dir=work) as private:
                    web.execute_check([sys.executable, '-c',
                        'from pathlib import Path; import sys,time; Path(sys.argv[1]).write_text("ready"); time.sleep(60)',
                        str(work / f'slow-{width}.ready')], Path(private), options['cancel_event'])
                raise AssertionError('Slow worker was not cancelled')
            return real_run(payload, output, **options)
        # Only the first slow.pdf submission per viewport is delayed, not retry.
        def run_viewport(browser, server, viewport):
            nonlocal pending_slow
            pending_slow = [viewport['width']]
            return exercise(browser, f'http://127.0.0.1:{server.server_port}', work, viewport)
        web.run_check = controlled_run
        try:
            with web.LocalServer(('127.0.0.1', 0), assets, reports) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    with sync_playwright() as playwright:
                        browser = playwright.chromium.launch()
                        try:
                            viewports = ({'width': 1200, 'height': 900}, {'width': 390, 'height': 844})
                            results = [run_viewport(browser, server, viewport) for viewport in viewports]
                            report_filter_results = [exercise_report_filters(browser, root, viewport)
                                                     for viewport in viewports]
                        finally:
                            browser.close()
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            web.run_check = real_run
        assert all(hashlib.sha256((work / name).read_bytes()).hexdigest() == sha for name, sha in originals.items())
        evidence = {'synthetic_only': True, 'engine': 'chromium', 'originals_unchanged': True,
                    'cancellation_control': 'declared slow subprocess; retry uses real CLI', 'results': results,
                    'report_filter_results': report_filter_results}
        if args.out:
            args.out.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
        print('Chromium desktop/mobile workflow controls passed; original hashes unchanged.')


if __name__ == '__main__':
    main()
