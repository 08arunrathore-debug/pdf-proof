'use strict';
const byId = id => document.getElementById(id);
const form = byId('check-form');
const error = byId('scan-error');
const result = byId('scan-result');
const progress = byId('progress');
let session;
let selectedFiles = [];
let records = [];
let running = false;
let cancelled = false;
let activeJob;
const labels = {clear: 'Complete and clear within scope', blocked: 'Complete with blocking findings',
  incomplete: 'Required coverage incomplete', failed: 'Inspection failed', cancelled: 'Cancelled or not started',
  waiting: 'Waiting', running: 'Inspecting locally…'};

function showError(message) {
  error.textContent = message;
  error.hidden = false;
}
async function fetchLocal(url, options) {
  try { return await fetch(url, options); }
  catch (_) {
    throw new Error('The local server is offline or the connection was interrupted. A check may still be running. Reconnect to cancel it, or stop the server before closing this page.');
  }
}
async function api(url, payload) {
  const response = await fetchLocal(url, payload === undefined ? {} : {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-PDFProof-Token': session.token}, body: JSON.stringify(payload)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'The local check could not complete.');
  return data;
}
function updateProfile() {
  const key = byId('profile').value;
  const profile = session && session.profiles[key];
  for (const input of form.querySelectorAll('input[name="checks"]')) {
    input.disabled = key !== 'custom';
    if (profile) input.checked = profile.modules.includes(input.value);
  }
  byId('custom-scope').hidden = key !== 'custom';
  if (key !== 'custom') byId('scope').value = 'full';
  byId('profile-help').textContent = profile ? profile.scope : 'Choose modules and a restricted scope below. Required incomplete checks still return exit 2.';
  const allowedOCR = ['custom', 'combined', 'extended-privacy', 'ocr-assisted'].includes(key);
  byId('ocr').disabled = !session?.ocr || !allowedOCR || key === 'ocr-assisted';
  if (!allowedOCR) byId('ocr').checked = false;
  if (key === 'ocr-assisted') byId('ocr').checked = true;
  byId('ocr-languages').disabled = !session?.ocr || !allowedOCR;
}
async function connect() {
  const response = await fetchLocal('/api/session');
  if (!response.ok) throw new Error('Unable to connect. Restart the local server and reload.');
  session = await response.json();
  const language = byId('ocr-languages');
  language.replaceChildren();
  const languages = session.ocr_languages;
  const choices = languages.length > 1 ? [languages.join('+'), ...languages] : languages;
  for (const value of choices) language.add(new Option(value, value));
  byId('ocr-status').textContent = session.ocr
    ? 'Local OCR configured. The run verifies execution and models; recognized text can be missed or misread.'
    : session.dependencies.ocr.configured ? 'Configured OCR executable is unavailable. Check its local installation path and restart the server.' : 'Local OCR is not configured. Restart pdfproof-web with --ocr and --ocr-data to enable it.';
  byId('validator-status').textContent = session.validator
    ? 'veraPDF configured. The run verifies its executable, pinned version and PDF/UA-1 output.'
    : session.dependencies.validator.configured ? 'Configured veraPDF executable is unavailable. Checks will report its failure; fix the installation path and restart the server.' : 'veraPDF is not configured. Machine validation will be skipped in combined checks. Restart with --verapdf to enable it.';
  for (const option of byId('profile').options) {
    option.disabled = (option.value === 'ocr-assisted' && !session.ocr) || (option.value === 'pdfua-machine' && !session.validator);
  }
  updateProfile();
}
function selectFiles(files) {
  if (running) return;
  if (files.length > 20) { byId('candidate').value = ''; selectedFiles = []; byId('candidate').required = true; byId('selection-summary').textContent = 'No PDFs selected.'; showError('Select at most 20 PDFs per batch.'); return; }
  if (files.some(file => !file.name.toLowerCase().endsWith('.pdf') || !file.size || file.size > 20 * 1024 * 1024)) {
    byId('candidate').value = ''; selectedFiles = []; byId('candidate').required = true; byId('selection-summary').textContent = 'No PDFs selected.'; showError('Each selected file must be a nonempty PDF no larger than 20 MiB.'); return;
  }
  selectedFiles = files;
  byId('candidate').required = !files.length;
  byId('selection-summary').textContent = files.length ? `${files.length} PDF(s) selected · ${files.map(file => file.name).join(', ')}` : 'No PDFs selected.';
  byId('retry-failed').hidden = true;
  error.hidden = true;
}
byId('candidate').addEventListener('change', event => selectFiles(Array.from(event.target.files)));
byId('clear-files').addEventListener('click', () => { byId('candidate').value = ''; selectFiles([]); });
const dropZone = byId('drop-zone');
for (const type of ['dragenter', 'dragover']) dropZone.addEventListener(type, event => { event.preventDefault(); if (!running) dropZone.classList.add('dragging'); });
for (const type of ['dragleave', 'drop']) dropZone.addEventListener(type, event => { event.preventDefault(); dropZone.classList.remove('dragging'); });
dropZone.addEventListener('drop', event => selectFiles(Array.from(event.dataTransfer.files)));
byId('profile').addEventListener('change', updateProfile);
byId('high-contrast').addEventListener('change', event => document.body.classList.toggle('higher-contrast', event.target.checked));
byId('large-text').addEventListener('change', event => document.body.classList.toggle('larger-text', event.target.checked));

function readFile(file, max, label) {
  if (!file || !file.size || file.size > max) throw new Error(`${label} is empty or exceeds its size limit.`);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new Error(`Unable to read ${label}.`));
    reader.readAsDataURL(file);
  });
}
function outcome(record) {
  if (!record.summary) return record.state;
  if (record.summary.error) return 'failed';
  return record.summary.exit_code === 2 ? 'incomplete' : record.summary.exit_code === 1 ? 'blocked' : 'clear';
}
function link(text, href, download) {
  const a = document.createElement('a');
  a.textContent = text;
  a.href = href;
  a.className = 'button secondary';
  if (download) a.download = download;
  else { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  return a;
}
function renderResults() {
  const list = byId('batch-results');
  list.replaceChildren();
  const filter = byId('result-filter').value;
  for (const record of records) {
    const state = outcome(record);
    const li = document.createElement('li');
    li.dataset.outcome = state;
    li.hidden = filter !== 'all' && filter !== state;
    const heading = document.createElement('h4');
    heading.textContent = record.file.name;
    const status = document.createElement('p');
    status.textContent = labels[state] || state;
    li.append(heading, status);
    if (record.message) {
      const message = document.createElement('p');
      message.textContent = record.message;
      li.append(message);
    }
    if (record.summary) {
      const summary = record.summary;
      const text = document.createElement('p');
      text.textContent = `Profile ${summary.profile} · Exit ${summary.exit_code} · ${summary.findings} finding(s), ${summary.review_findings} human review item(s) · ${Object.entries(summary.coverage).map(([k,v]) => `${k}: ${v}`).join(' · ')}`;
      const actions = document.createElement('div');
      actions.className = 'scan-actions';
      actions.append(link('Open report in new tab', summary.html), link('Download JSON', summary.json, 'pdfproof-report.json'), link('Download HTML', summary.html, 'pdfproof-report.html'));
      li.append(text, actions);
    }
    list.append(li);
  }
  const finished = records.filter(record => !['waiting', 'running'].includes(record.state)).length;
  const counts = ['clear', 'blocked', 'incomplete', 'failed', 'cancelled'].map(state => `${records.filter(record => outcome(record) === state).length} ${state}`).join(' · ');
  const unresolved = records.some(record => ['waiting', 'running', 'cancelled', 'failed', 'incomplete'].includes(outcome(record)));
  const exit = unresolved ? 2 : records.some(record => outcome(record) === 'blocked') ? 1 : 0;
  byId('result-summary').textContent = `${finished}/${records.length} finished · ${counts}. Batch ${running ? 'in progress' : `exit ${exit}`}.`;
  byId('retry-failed').hidden = running || !selectedFiles.length || !records.some(record => ['failed', 'cancelled'].includes(outcome(record)));
}
byId('result-filter').addEventListener('change', renderResults);
function setRunning(value) {
  running = value;
  for (const input of form.querySelectorAll('input,select,textarea,button')) input.disabled = value;
  byId('cancel-check').disabled = false;
  byId('cancel-check').hidden = !value && !activeJob;
  if (!value) updateProfile();
  form.setAttribute('aria-busy', String(value));
}
function configuration() {
  const profile = byId('profile').value;
  const checks = Array.from(form.querySelectorAll('input[name="checks"]:checked'), input => input.value);
  const terms = byId('terms').value;
  const baseline = byId('baseline').files[0];
  const approval = byId('approval').files[0];
  const scope = byId('scope').value;
  const ocr = byId('ocr').checked;
  if (!checks.length) throw new Error('Choose at least one check.');
  if (terms && !checks.includes('privacy')) throw new Error('Enable privacy to use sensitive terms.');
  if ((['native-text', 'standard-privacy', 'extended-privacy', 'ocr-assisted'].includes(profile) || scope === 'native-text' || ocr) && !terms.trim()) throw new Error('This profile or scope requires sensitive terms. Re-enter terms before a retry.');
  if (baseline && !checks.includes('accessibility')) throw new Error('Enable accessibility to compare a baseline.');
  if (approval && !baseline) throw new Error('Select the baseline PDF for this approval manifest.');
  if (profile === 'tagged-order' && (!baseline || !approval)) throw new Error('Tagged-order requires a baseline PDF and its approval manifest.');
  if ((profile === 'pdfua-machine' || scope === 'pdfua-machine') && (!session.validator || baseline || checks.length !== 1 || checks[0] !== 'accessibility')) throw new Error('Machine-only checks require configured veraPDF, accessibility only and no baseline.');
  if (scope === 'native-text' && (checks.length !== 1 || checks[0] !== 'privacy')) throw new Error('Native-text scope requires privacy only.');
  if (ocr && (!session.ocr || scope !== 'full' || !checks.includes('privacy'))) throw new Error('OCR requires a configured local engine and full privacy scope.');
  const payload = {checks, scope, terms, ocr, ocr_languages: byId('ocr-languages').value,
    fail_on: byId('fail-on').value, match: byId('matching').value};
  if (profile !== 'custom') payload.profile = profile;
  return {payload, baseline, approval};
}
async function cancelActive() {
  cancelled = true;
  byId('cancel-check').disabled = true;
  progress.textContent = 'Stopping the active check and skipping remaining files. Waiting for local cleanup…';
  if (activeJob) {
    const identity = activeJob;
    try {
      await api(`/api/jobs/${identity}/cancel`, {});
      for (let attempt = 0; attempt < 60; attempt++) {
        const state = await api(`/api/jobs/${identity}`);
        if (['completed', 'failed', 'cancelled'].includes(state.state)) {
          if (!running && activeJob === identity) {
            activeJob = undefined;
            byId('cancel-check').hidden = true;
            progress.textContent = 'The local check stopped. Review existing reports and retry after re-entering terms.';
          }
          return true;
        }
        await new Promise(resolve => setTimeout(resolve, 250));
      }
      throw new Error('Local cancellation has not finished. Wait, then cancel again or stop the server.');
    } catch (e) { showError(e.message); byId('cancel-check').disabled = false; return false; }
  }
  return true;
}
byId('cancel-check').addEventListener('click', cancelActive);
async function inspect(recordsToRun) {
  error.hidden = true;
  let config;
  try {
    if (activeJob) throw new Error('A previous check may still be running. Confirm cancellation before starting another batch.');
    if (!selectedFiles.length) throw new Error('Select at least one PDF.');
    if (!session) await connect();
    config = configuration();
  } catch (e) { showError(e.message); return; }
  cancelled = false;
  setRunning(true);
  result.hidden = false;
  byId('result-filter').value = 'all';
  for (const record of recordsToRun) { record.state = 'waiting'; delete record.summary; delete record.message; }
  renderResults();
  try {
    if (config.baseline) config.payload.baseline = await readFile(config.baseline, 20 * 1024 * 1024, 'Baseline PDF');
    if (config.approval) config.payload.approval = await readFile(config.approval, 16384, 'Approval manifest');
    for (const record of recordsToRun) {
      if (cancelled) { record.state = 'cancelled'; continue; }
      record.state = 'running';
      renderResults();
      progress.textContent = `Inspecting document ${records.indexOf(record) + 1} of ${records.length} locally. Each check has a 100-second limit.`;
      try {
        const pdf = await readFile(record.file, 20 * 1024 * 1024, 'PDF');
        if (cancelled) { record.state = 'cancelled'; continue; }
        const job = await api('/api/jobs', {...config.payload, pdf});
        activeJob = job.id;
        if (cancelled) await cancelActive();
        while (true) {
          const state = await api(`/api/jobs/${activeJob}`);
          if (state.state === 'completed') { record.state = 'completed'; record.summary = state.result; break; }
          if (state.state === 'failed') { record.state = 'failed'; record.message = state.error; break; }
          if (state.state === 'cancelled') { record.state = 'cancelled'; break; }
          await new Promise(resolve => setTimeout(resolve, 250));
        }
        activeJob = undefined;
      } catch (e) {
        record.state = 'failed';
        record.message = e.message;
        if (activeJob) { cancelled = true; if (await cancelActive()) activeJob = undefined; }
      }
      renderResults();
    }
  } catch (e) {
    showError(e.message);
    for (const record of recordsToRun) if (['waiting', 'running'].includes(record.state)) { record.state = 'failed'; record.message = 'Check not completed; correct the configuration and retry.'; }
  } finally {
    // No terms or uploaded base64 are retained for automatic retries.
    config = undefined;
    byId('terms').value = '';
    setRunning(false);
    renderResults();
    progress.textContent = activeJob ? 'Connection lost. Cancellation is unconfirmed; stop the local server before closing.' : cancelled ? 'Batch stopped. Completed reports remain available.' : 'Batch finished. Review coverage and human review items before publishing.';
    result.focus();
  }
}
form.addEventListener('submit', event => {
  event.preventDefault();
  if (running) return;
  records = selectedFiles.map(file => ({file, state: 'waiting'}));
  inspect(records);
});
byId('retry-failed').addEventListener('click', () => { if (!running) inspect(records.filter(record => ['failed', 'cancelled'].includes(outcome(record)))); });
window.addEventListener('beforeunload', event => { if (running || activeJob) { event.preventDefault(); event.returnValue = ''; } });
connect().catch(e => showError(e.message));
