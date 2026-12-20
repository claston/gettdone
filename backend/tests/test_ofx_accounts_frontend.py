"""Run the actual Free summary formatter with native OFX account evidence."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="Requires Node for the browser functions")
def test_free_never_renders_foreign_amounts_as_brl():
    source = (Path(__file__).resolve().parents[2] / "frontend/ofx-convert.js").read_text(encoding="utf-8")
    functions = []
    for name in ("formatCurrency", "accountLabel", "ofxReviewNotice", "renderAccountKpis", "escapeAttr", "roundMoney",
                 "parseMoneyInput", "parsePtBrMoney", "buildPatchFromHistoryRow",
                 "buildDerivedSummaryFromRows", "isOpeningBalanceRow", "normalizeTextToken"):
        match = re.search(r"(?m)^  function " + name + r"\(", source)
        end = source.index("\n  }", match.end()) + len("\n  }")
        functions.append(source[match.start():end])
    program = """
const assert = require('node:assert/strict');
const state = {previewRows: []}, kpis = {};
const buildReviewWarningsMarkup = () => "";
for (const parse of [parseMoneyInput, parsePtBrMoney]) {
  assert.equal(parse("100,100"), 100.10);
  assert.equal(parse("1.234,56"), 1234.56);
  assert.equal(parse("0,00"), 0);
  for (const raw of ["2,675", "0,004", "90071992547409,93", "1,0000000000000000001"]) {
    assert.equal(parse(raw), null);
  }
}
assert.equal(parseMoneyInput("2.675"), null);
assert.equal(parsePtBrMoney("-0,01"), -0.01);
assert.equal(buildPatchFromHistoryRow("A", {amount:-0.01}).debit, 0.01);
assert.equal(buildDerivedSummaryFromRows([{amount:70000000000000}, {amount:0.01}, {amount:-70000000000000}]).netTotal, 0.01);
for (const currency of ['USD', 'EUR', 'BRL']) {
  const scope = {ofx_native: true, bank_code: '033', account_number: '0001', currency,
    closing_balance: 0, ledger_asof: '20261130', block_id: 'A'};
  state.analysisSnapshot = {document_parts: [{statement_account: scope}]};
  state.previewRows = [{amount: -9.9, statement_account: {...scope, ofx_review: {net_change: -2.1, outside_end: true}}}];
  renderAccountKpis(state.analysisSnapshot);
  assert.ok(kpis.innerHTML.includes('9,90') && kpis.innerHTML.includes('0,00'));
  assert.ok(kpis.innerHTML.includes('Banco 033') && kpis.innerHTML.includes('Conta 0001'));
  assert.ok(kpis.innerHTML.includes('2,10') && kpis.innerHTML.includes('Confira'));
  assert.ok(kpis.innerHTML.includes('fora do período'));
  state.previewRows[0].statement_account.ofx_review = {net_change: 0};
  renderAccountKpis(state.analysisSnapshot);
  assert.ok(!kpis.innerHTML.includes('2,10') && !kpis.innerHTML.includes('fora do período'));
  assert.equal(kpis.innerHTML.includes('R$'), currency === 'BRL');
  if (currency !== 'BRL') assert.ok(formatCurrency(-9.9).includes(currency));
}
state.analysisSnapshot = {file_type: "pdf", layout_inference_name: "wise_extrato_usd_v1"};
assert.equal(formatCurrency(9.9), "9,90");
state.analysisSnapshot = {file_type: "ofx", document_parts: [{statement_account: {ofx_native: true}}]};
assert.equal(formatCurrency(9.9), "9,90");
const pdf = {bank_branch: "0017", account_number: "12345-6", block_id: "A", closing_balance: 130};
state.analysisSnapshot = {document_parts: [{statement_account: pdf, opening_balance: 100, closing_balance: 130}]};
state.previewRows = [{amount: 60, statement_account: {...pdf, account_review: {
  net_change: 10, calculated_closing_balance: 140, difference: -10
}}}];
renderAccountKpis(state.analysisSnapshot);
assert.match(kpis.innerHTML, /Conta 12345-6.*130,00.*140,00.*10,00.*Confira/s);
state.previewRows[0].statement_account.account_review = {net_change: 0, outside_start: true};
renderAccountKpis(state.analysisSnapshot);
assert.match(kpis.innerHTML, /antes do início/);
assert.ok(!kpis.innerHTML.includes('140,00'));
state.previewRows[0].statement_account = pdf;
renderAccountKpis(state.analysisSnapshot);
assert.ok(!kpis.innerHTML.includes('role="alert"'));
"""
    subprocess.run([NODE, "-e", "eval(" + json.dumps("\n".join(functions) + program) + ")"], check=True)
