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
    for name in ("formatCurrency", "accountLabel", "renderAccountKpis", "escapeAttr", "roundMoney",
                 "buildDerivedSummaryFromRows", "isOpeningBalanceRow", "normalizeTextToken"):
        match = re.search(r"(?m)^  function " + name + r"\(", source)
        end = source.index("\n  }", match.end()) + len("\n  }")
        functions.append(source[match.start():end])
    program = """
const assert = require('node:assert/strict');
const state = {previewRows: []}, kpis = {};
const buildReviewWarningsMarkup = () => "";
for (const currency of ['USD', 'EUR', 'BRL']) {
  const scope = {ofx_native: true, bank_code: '033', account_number: '0001', currency,
    closing_balance: 0, ledger_asof: '20261130', block_id: 'A'};
  state.analysisSnapshot = {document_parts: [{statement_account: scope}]};
  state.previewRows = [{amount: -9.9, statement_account: {...scope, edited: true}}];
  renderAccountKpis(state.analysisSnapshot);
  assert.ok(kpis.innerHTML.includes('9,90') && kpis.innerHTML.includes('0,00'));
  assert.ok(kpis.innerHTML.includes('Banco 033') && kpis.innerHTML.includes('Conta 0001'));
  assert.ok(kpis.innerHTML.includes('fora do OFX editado'));
  assert.equal(kpis.innerHTML.includes('R$'), currency === 'BRL');
  if (currency !== 'BRL') assert.ok(formatCurrency(-9.9).includes(currency));
}
"""
    subprocess.run([NODE, "-e", "eval(" + json.dumps("\n".join(functions) + program) + ")"], check=True)
