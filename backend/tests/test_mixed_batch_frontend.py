"""Run batch rendering and retry with synthetic jobs, without a browser dependency."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
SOURCE = Path(__file__).resolve().parents[2] / "frontend" / "ofx-convert.js"


@pytest.mark.skipif(NODE is None, reason="Node is required for frontend regressions")
@pytest.mark.parametrize("scenario", [
    "initial_failure", "retry", "mixed_feedback", "next_upload_failure", "next_submit_failure", "next_poll_failure",
    "next_results_loaded", "quota",
])
def test_batch_failure_and_retry(scenario):
    source = SOURCE.read_text(encoding="utf-8")
    functions = []
    for name in ("isFiscalBatchJob", "batchFailureMessage", "jobLabel", "openBatchJob", "orderedBatchJobs", "retryBatchJob",
                 "renderBatchResults", "runAsyncBatchConvert", "runConvert", "formatResetAt", "quotaMessage",
                 "publicMessage", "showBatchOutcome", "rememberBatch", "forgetPending", "reportInterruption",
                 "journeyError", "supportCode", "sessionMessage"):
        match = re.search(r"(?m)^  (?:async )?function " + name + r"\(", source)
        assert match is not None
        end = source.index("\n  }", match.end()) + len("\n  }")
        functions.append(source[match.start():end])
    setup = r"""
const assert = require('node:assert/strict');
class Element {
  constructor() { this.children = []; this.events = {}; this.classes = new Set(); }
  setAttribute(name, value) { this[name] = value; }
  set innerHTML(value) { this.children = []; }
  appendChild(child) { this.children.push(child); }
  addEventListener(name, callback) { this.events[name] = callback; }
  classList = {add: value => this.classes.add(value), remove: value => this.classes.delete(value)};
}
const document = { createElement: () => new Element() };
const batchResultsPanel = new Element();
const state = { initialized: true, isLoading: false, activeBatchId: 'batch-test', batchResults: [], batchViews: new Map(),
  selectionVersion: 0, conversionRuntime: {directBatchEnabled: true, batchMaxFiles: 4} };
const input = {};
const owner = {binding: "fixture"};
const confirmOwner = async () => {};
const shieldResults = () => {};
let reviewIntent = 0;
const newTrace = () => "fixture";
let trace = newTrace();
const pendingKey = "pending";
const writeTab = () => {};
const isQuotaLocked = () => false;
const getCapacityRetrySeconds = () => 0;
const isPdfFile = () => true;
const setEditorBusy = () => {};
const resetConversionSession = () => {
  state.selectionVersion++;
  state.activeBatchId = null;
  state.activeJobId = null;
  state.pendingBatch = null;
  renderBatchResults([]);
};
const convert = files => { input.files = files; return runConvert(); };
const setLoading = value => { state.isLoading = value; };
let statusMessage = "";
const setStatus = message => { statusMessage = message; };
const setProgressTarget = () => {};
const showProgressBar = () => {};
const startProgressDrift = () => {};
const hasUserSession = () => false;
const ensureAnonymousSession = async () => {};
const sha256File = async () => 'a'.repeat(64);
let nextBatchId = 'batch-test';
let failAt = null;
const uploadPreparedBatchFiles = async () => {
  if (failAt === 'upload') throw new Error('Synthetic upload failure');
};
const window = { crypto: { randomUUID: () => 'test-request' } };
let opened = [];
const applyConversionPayload = value => opened.push(value);
const focusReview = () => {};
const failed = { job_id: 'failed-id', filename: 'scan.pdf', status: 'failed',
  error_code: 'OcrFinancialAmbiguityError', error_message: 'Confira as páginas 2, 3.' };
const ready = { ...failed, status: 'completed', result: {analysis: {analysis_id: 'result'}} };
const requests = [];
let polled = { status: 'failed', jobs: [failed] };
const pollConversionBatch = async id => {
  assert.ok(['batch-test', 'second-batch'].includes(id));
  if (failAt === 'poll' && id === 'second-batch') throw new Error('Synthetic polling failure');
  return {batch_id: id, ...polled};
};
const fetchBatchJson = async (path, init) => {
  requests.push({path, init});
  if (failAt === 'submit' && path.endsWith('/submit')) throw new Error('Synthetic submit failure');
  return {batch_id: nextBatchId, jobs: polled.jobs, uploads: polled.jobs.map(({job_id}) => ({job_id}))};
};
const rows = () => batchResultsPanel.children[1].children;
"""
    scenarios = {
        "quota": """
for (const [failure_reason, label] of [
  ['weekly_quota_exceeded', /semanal/], ['monthly_pages_quota_exceeded', /páginas/],
  ['team_pages_unavailable', /equipe/], ['monthly_document_quota_exceeded', /mensal/], [null, /limite/]]) {
  const job = {...failed, error_code:'QuotaExceededError', failure_reason, error_message: null};
  assert.match(batchFailureMessage(job), label);
  renderBatchResults([job]);
  assert.equal(rows()[0].children.length, 1, 'Do not offer retry for quota failures');
}
assert.match(journeyError({status: 429, code:'public_request_limit'}, 'create'), /solicitações/);
assert.match(journeyError({status: 403, code:'batch_plan_required'}, 'create'), /por vez/);
assert.doesNotMatch(journeyError({status: 401, message:'Invalid token'}, 'create'), /token/);
""",
        "initial_failure": """
await convert([{name: 'scan.pdf', type: 'application/pdf', size: 100}]);
assert.equal(state.isLoading, false);
assert.equal(rows()[0].children[1].disabled, false, 'Retry must be enabled after initial processing ends');
assert.equal(statusMessage, 'Confira as páginas 2, 3.');
assert.equal(rows()[0].children[0].children.length, 1, 'Do not repeat the single error in the list');
""",
        "retry": """
renderBatchResults([failed]);
polled = {status: 'completed', jobs: [ready]};
await retryBatchJob(failed);
assert.equal(requests.length, 1);
assert.equal(requests[0].path, '/api/conversion-batches/batch-test/jobs/failed-id/retry');
assert.equal(requests[0].init.method, 'POST');
assert.equal(opened.length, 0, 'Retry must preserve the open review');
assert.equal(batchResultsPanel.classes.has('hidden'), false, 'Single retried result must remain accessible');
assert.equal(rows()[0].children[1].textContent, 'Revisar');
await rows()[0].children[1].events.click();
assert.deepEqual(opened, [ready.result]);
""",
        "mixed_feedback": """
for (const code of ['MonetaryPrecisionError', 'ConflictingPostingError']) {
  assert.equal(batchFailureMessage({...failed, error_code: code, error_message: 'Confira o extrato.'}), 'Confira o extrato.');
}
renderBatchResults([ready, {...failed, error_code: 'fiscal_invoice'},
  {...failed, error_code: 'InternalError', error_message: 'SECRET diagnostic'}]);
assert.equal(rows()[0].children[1].textContent, 'Revisar');
assert.equal(rows()[1].children.length, 1, 'Fiscal notes must not offer bank retry');
assert.match(rows()[1].children[0].children[0].textContent, /Nota fiscal identificada/);
assert.doesNotMatch(rows()[2].children[0].children[1].textContent, /SECRET/);
assert.equal(isFiscalBatchJob({...failed, error_code: 'UnsupportedDocumentContentError',
  error_message: 'Este arquivo é uma nota fiscal eletrônica (NF-e ou NFS-e), não um extrato.'}), true);
""",
        "next_results_loaded": """
await convert([{name: 'first.pdf', type: 'application/pdf', size: 100}]);
nextBatchId = 'second-batch';
polled = {status: 'failed', jobs: [{...failed, job_id: 'second-job', filename: 'second.pdf'}]};
await convert([{name: 'second.pdf', type: 'application/pdf', size: 100}]);
assert.equal(state.activeBatchId, 'second-batch');
assert.equal(state.batchResults[0].job_id, 'second-job');
assert.equal(rows()[0].children[1].disabled, false);
await retryBatchJob(state.batchResults[0]);
assert.equal(requests.find(item => item.path.endsWith('/retry')).path,
  '/api/conversion-batches/second-batch/jobs/second-job/retry');
""",
    }
    failure_scenario = """
await convert([{name: 'first.pdf', type: 'application/pdf', size: 100}]);
nextBatchId = 'second-batch';
failAt = 'FAILURE_STAGE';
const pending = convert([{name: 'second.pdf', type: 'application/pdf', size: 100}]);
assert.equal(state.batchResults.length, 0, 'The previous selection must be retired before upload');
await pending;
assert.equal(state.activeBatchId, null);
if (failAt !== "upload") {
  assert.equal(state.pendingBatch.id, "second-batch");
  const sent = requests.length;
  failAt = null;
  await runConvert();
  assert.equal(requests.length, sent, "Recovery only polls, never replays a POST");
  assert.equal(state.activeBatchId, "second-batch");
  assert.equal(state.pendingBatch, null);
  return;
}
assert.equal(state.batchResults.length, 0);
assert.ok(batchResultsPanel.classes.has('hidden'));
await retryBatchJob(failed);
assert.ok(!requests.some(item => item.path.endsWith('/retry')));
"""
    scenarios.update({f"next_{stage}_failure": failure_scenario.replace("FAILURE_STAGE", stage)
                      for stage in ("upload", "submit", "poll")})
    program = (setup + "\n".join(functions) + "\n(async () => {" + scenarios[scenario]
               + "})().catch(e => {console.error(e); process.exitCode = 1;});")
    result = subprocess.run([NODE, "-"], input=program, text=True, encoding="utf-8", capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
