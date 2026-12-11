'use strict';
const form = document.getElementById('check-form');
const error = document.getElementById('scan-error');
const result = document.getElementById('scan-result');
const progress = document.getElementById('progress');
const button = document.getElementById('run-check');
let session;
async function fetchLocal(url, options) {
  try {
    return await fetch(url, options);
  } catch (_) {
    session = undefined;
    throw new Error(`The local server is offline or the connection was interrupted. Start pdfproof-web --port ${location.port} in a terminal, keep it running, then reload this page.`);
  }
}
async function connect() {
  const response = await fetchLocal('/api/session');
  if (!response.ok) throw new Error('Unable to connect. Restart the local server and reload.');
  session = await response.json();
  document.getElementById('ocr').disabled = !session.ocr;
  document.querySelector('option[value="pdfua-machine"]').disabled = !session.validator;
  document.getElementById('ocr-status').textContent = session.ocr
    ? 'Local OCR configured. Requires full privacy checks and sensitive terms. Recognition can miss or misread text; coverage remains partial.'
    : 'Local OCR is not configured. Restart pdfproof-web with --ocr and --ocr-data to enable it.';
  document.getElementById('validator-status').textContent = session.validator
    ? 'veraPDF configured: PDF/UA-1 machine validation will run for accessibility checks.'
    : 'veraPDF is not configured: machine validation will be skipped. Restart with --verapdf to enable it.';
}
connect().catch(e => { error.hidden = false; error.textContent = e.message; });
function readFile(file, max, label) {
  if (file.size === 0 || file.size > max) throw new Error(`${label} is empty or exceeds its size limit.`);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new Error(`Unable to read ${label}.`));
    reader.readAsDataURL(file);
  });
}
form.addEventListener('submit', async event => {
  event.preventDefault();
  error.hidden = true;
  result.hidden = true;
  button.disabled = true;
  form.setAttribute('aria-busy', 'true');
  progress.textContent = 'Checking locally… this may take up to 100 seconds.';
  try {
    const checks = Array.from(form.querySelectorAll('input[name="checks"]:checked'), x => x.value);
    if (!checks.length) throw new Error('Choose at least one check.');
    const terms = document.getElementById('terms').value;
    const baseline = document.getElementById('baseline').files[0];
    const approval = document.getElementById('approval').files[0];
    const scope = document.getElementById('scope').value;
    if (terms && !checks.includes('privacy')) throw new Error('Enable privacy to use sensitive terms.');
    if (baseline && !checks.includes('accessibility')) throw new Error('Enable accessibility to compare a baseline.');
    if (approval && !baseline) throw new Error('Select the baseline PDF for this approval manifest.');
    if (scope === 'native-text' && (checks.length !== 1 || checks[0] !== 'privacy' || !terms.trim()))
      throw new Error('Native-text scope requires privacy only and sensitive terms.');
    if (scope === 'pdfua-machine' && (checks.length !== 1 || checks[0] !== 'accessibility' || baseline))
      throw new Error('Machine-only scope requires accessibility only and no baseline.');
    const ocr = document.getElementById('ocr').checked;
    if (ocr && (scope !== 'full' || !checks.includes('privacy') || !terms.trim()))
      throw new Error('OCR requires full privacy checks and sensitive terms.');
    const payload = {checks, terms, scope, ocr, fail_on: document.getElementById('fail-on').value, match: document.getElementById('matching').value,
      pdf: await readFile(document.getElementById('candidate').files[0], 20 * 1024 * 1024, 'PDF')};
    if (baseline) payload.baseline = await readFile(baseline, 20 * 1024 * 1024, 'Baseline PDF');
    if (approval) payload.approval = await readFile(approval, 16384, 'Approval manifest');
    if (!session) await connect();
    const response = await fetchLocal('/api/check', {method: 'POST', headers: {'Content-Type': 'application/json',
      'X-PDFProof-Token': session.token}, body: JSON.stringify(payload)});
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 403) session = undefined;
      throw new Error(data.error || 'The check could not complete.');
    }
    const explanation = data.exit_code === 2 ? 'Required coverage is incomplete or failed. Review the report before publishing.'
      : data.exit_code === 1 ? 'The scoped check completed with a blocking finding.'
      : 'The scoped check completed. No findings meet the selected blocking threshold.';
    document.getElementById('result-summary').textContent = `${data.findings} finding(s) · Exit ${data.exit_code}. ${explanation}`;
    document.getElementById('result-coverage').textContent = Object.entries(data.coverage).map(([k,v]) => `${k}: ${v}`).join(' · ');
    const inspectionError = document.getElementById('result-error');
    inspectionError.hidden = !data.error;
    inspectionError.textContent = data.error ? `Input inspection: ${data.error}` : '';
    document.getElementById('result-html').href = data.html;
    document.getElementById('download-html').href = data.html;
    document.getElementById('result-json').href = data.json;
    result.hidden = false;
    progress.textContent = 'Check finished.';
    document.getElementById('terms').value = '';
    for (const id of ['candidate', 'baseline', 'approval']) document.getElementById(id).value = '';
    result.focus();
  } catch (e) {
    error.textContent = e.message || 'Unable to run the local check.';
    error.hidden = false;
    progress.textContent = 'Check did not finish.';
  } finally {
    button.disabled = false;
    form.removeAttribute('aria-busy');
  }
});
