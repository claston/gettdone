import type { BalanceCheck, Conversion, Transaction } from "@/domain/workspace";
import { formatCurrency } from "@/domain/workspace";
import {
  fieldReviewWarnings,
  reviewWarningText,
} from "@/domain/review-warnings";

const money = formatCurrency;
const difference = (value: number) =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${money(Math.abs(value))}`;

function BalanceEquation({
  check,
  statement = false,
  showResult = true,
}: {
  check: BalanceCheck;
  statement?: boolean;
  showResult?: boolean;
}) {
  const backwards = check.order === "descending";
  return (
    <div className="balance-equation">
      <p>
        {statement ? "Saldo de abertura" : "Saldo de referência"}:{" "}
        <strong>{money(check.referenceBalance)}</strong>
        {!statement && check.referenceDate && (
          <span>
            {" "}
            ({check.referenceDate}
            {check.referencePage ? `, pág. ${check.referencePage}` : ""})
          </span>
        )}
      </p>
      <p>
        {statement
          ? "Entradas e saídas"
          : `${check.movementsCount} ${check.movementsCount === 1 ? "lançamento considerado" : "lançamentos considerados"}`}
        : {money(check.creditsTotal)} em créditos e {money(check.debitsTotal)}{" "}
        em débitos.
      </p>
      {backwards && (
        <p>
          O extrato está em ordem decrescente; a conferência desfaz os
          movimentos para chegar ao saldo anterior.
        </p>
      )}
      {statement && !!check.netYield && (
        <p>Rendimento líquido do resumo {money(check.netYield)}.</p>
      )}
      <p className="balance-calculation">
        {money(check.referenceBalance)} {backwards ? "−" : "+"}{" "}
        {money(check.creditsTotal)} {backwards ? "+" : "−"}{" "}
        {money(check.debitsTotal)}
        {statement &&
          !!check.netYield &&
          ` ${check.netYield < 0 ? "−" : "+"} ${money(Math.abs(check.netYield))}`}
        {" = "}
        {money(check.expectedBalance)}
      </p>
      {showResult && (
        <>
          <p>
            Saldo esperado: <strong>{money(check.expectedBalance)}</strong>.
            Saldo registrado: <strong>{money(check.reportedBalance)}</strong>.
          </p>
          <p>
            Diferença (registrado − esperado):{" "}
            <strong>{difference(check.difference)}</strong>.
          </p>
        </>
      )}
    </div>
  );
}

export function BalanceReviewNotice({
  conversion,
}: {
  conversion: Conversion;
}) {
  const rows = conversion.transactions.filter(
    (row) =>
      !row.isDeleted &&
      row.warningTypes?.includes("balance_consistency_failed"),
  );
  const warnings =
    conversion.reviewWarnings ??
    conversion.transactions.flatMap((row) => row.warningTypes ?? []);
  const summaryWarning = warnings.includes("printed_summary_balance_mismatch");
  const financialWarning = warnings.includes("financial_validation_failed");
  const periodWarning = warnings.includes("document_period_unavailable");
  const blockWarning = warnings.includes("statement_blocks_not_contiguous");
  const controlWarning = warnings.includes(
    "ocr_control_confidence_unconfirmed",
  );
  const controlsUnavailable = warnings.includes("ocr_controls_unavailable");
  const structureWarning = warnings.includes("ocr_structure_review_required");
  const manualReview = warnings.includes("manual_review_recommended");
  const balanceWarning = Boolean(
    rows.length ||
    summaryWarning ||
    financialWarning ||
    conversion.statementBalanceCheck,
  );
  const changedAmounts = conversion.transactions.some(
    (row) =>
      row.isDeleted ||
      row.fieldStates.credit === "EDITED" ||
      row.fieldStates.debit === "EDITED",
  );
  const ocrBalanceMatches =
    conversion.ocrBalanceMatches &&
    !balanceWarning &&
    !blockWarning &&
    !conversion.partialStatement &&
    !controlsUnavailable &&
    !changedAmounts;
  const reviewGuidance =
    !changedAmounts &&
    (!balanceWarning ||
      conversion.reviewGuidance?.category === "financial_discrepancy") &&
    !(
      conversion.reviewGuidance?.category === "information" &&
      (blockWarning ||
        conversion.partialStatement ||
        controlWarning ||
        controlsUnavailable ||
        structureWarning ||
        periodWarning)
    )
      ? conversion.reviewGuidance
      : null;
  if (
    !reviewGuidance &&
    !rows.length &&
    !summaryWarning &&
    !financialWarning &&
    !periodWarning &&
    !blockWarning &&
    !controlWarning &&
    !controlsUnavailable &&
    !structureWarning &&
    !manualReview &&
    !ocrBalanceMatches &&
    !conversion.statementBalanceCheck
  )
    return null;
  const guidance = (
    <p>
      Os avisos mostram os valores da conferência registrada. Confira os
      lançamentos e os saldos no PDF antes de alterar valores ou marcar como
      revisado.
    </p>
  );
  return (
    <div
      className={`page-sync-notice balance-review-notice${balanceWarning ? " has-financial-error" : ""}`}
      role="status"
      aria-label="Conferência do documento"
    >
      {reviewGuidance && (
        <p>
          <strong>{reviewGuidance.title}</strong> {reviewGuidance.message}
        </p>
      )}
      {manualReview &&
        !reviewGuidance &&
        !balanceWarning &&
        !periodWarning &&
        !blockWarning &&
        !controlWarning &&
        !controlsUnavailable &&
        !structureWarning && (
          <p>
            Revise os lançamentos e confira os dados no documento original antes
            de exportar. A conversão foi concluída com recomendação de revisão
            manual.
          </p>
        )}
      {ocrBalanceMatches && (
        <p>
          <strong>Saldo calculado confere com os saldos lidos.</strong>
          {conversion.transactions.some((row) =>
            Object.values(row.fieldStates).includes("SUSPECTED"),
          ) && " Os campos destacados ainda precisam de conferência."}
        </p>
      )}
      {controlWarning && (
        <p>
          Confira os saldos no PDF: a leitura desses valores teve confiança
          abaixo do limite.
        </p>
      )}
      {controlsUnavailable && (
        <p>
          Não foi possível identificar os saldos de abertura e fechamento para
          conferir o documento.
        </p>
      )}
      {structureWarning && (
        <p>
          A organização de algumas linhas precisa de conferência no PDF. Esse
          aviso se refere ao documento.
        </p>
      )}
      {periodWarning && (
        <p>
          <strong>Período do documento não identificado.</strong> Os movimentos
          legíveis foram convertidos. Confira a cobertura no PDF original; as
          datas dos lançamentos não comprovam que o mês está completo.
        </p>
      )}
      {blockWarning && (
        <p>
          <strong>Blocos do extrato precisam de conferência.</strong> Os
          movimentos de todos os blocos foram convertidos. Confira a sequência
          dos períodos e dos saldos no PDF original; não há saldo global
          confirmado.
        </p>
      )}
      {balanceWarning && <strong>Saldos precisam de conferência.</strong>}{" "}
      {rows.length > 0 && (
        <span>
          {rows.length}{" "}
          {rows.length === 1
            ? "lançamento com saldo divergente"
            : "lançamentos com saldo divergente"}
          . Abra o aviso na linha para ver a comparação.
        </span>
      )}
      {(summaryWarning || conversion.statementBalanceCheck) && (
        <p>
          <strong>
            Saldo final não confere com o saldo de abertura e os lançamentos.
          </strong>
        </p>
      )}
      {financialWarning &&
        reviewGuidance?.category !== "financial_discrepancy" && (
          <p>
            Os controles financeiros do extrato não fecharam com os lançamentos
            convertidos.
          </p>
        )}
      {conversion.statementBalanceCheck && (
        <>
          <p>
            Saldo esperado:{" "}
            <strong>
              {money(conversion.statementBalanceCheck.expectedBalance)}
            </strong>
            . Saldo registrado:{" "}
            <strong>
              {money(conversion.statementBalanceCheck.reportedBalance)}
            </strong>
            .
          </p>
          <p>
            Diferença (registrado − esperado):{" "}
            <strong>
              {difference(conversion.statementBalanceCheck.difference)}
            </strong>
            .
          </p>
          <details>
            <summary>Ver cálculo do saldo final</summary>
            <BalanceEquation
              check={conversion.statementBalanceCheck}
              statement
              showResult={false}
            />
            {guidance}
          </details>
        </>
      )}
      {balanceWarning && !conversion.statementBalanceCheck && guidance}
    </div>
  );
}

export function TransactionReviewNote({
  transaction,
  onShowReference,
}: {
  transaction: Transaction;
  onShowReference?(): void;
}) {
  const warnings = fieldReviewWarnings(transaction.warningTypes ?? []);
  if (!warnings.length) return null;
  const id = `review-${transaction.id}`;
  if (
    !transaction.balanceCheck ||
    !warnings.includes("balance_consistency_failed")
  )
    return (
      <p id={id} className="transaction-review-note">
        {reviewWarningText(warnings)}
      </p>
    );
  const remaining = warnings.filter(
    (code) => code !== "balance_consistency_failed",
  );
  return (
    <details id={id} className="transaction-review-note">
      <summary>
        Saldo não confere · diferença{" "}
        {difference(transaction.balanceCheck.difference)}
      </summary>
      <BalanceEquation check={transaction.balanceCheck} />
      {onShowReference && (
        <button type="button" onClick={onShowReference}>
          Ver lançamento de referência
        </button>
      )}
      <p>Confira o lançamento e os saldos de referência no PDF.</p>
      {remaining.length > 0 && <p>{reviewWarningText(remaining)}</p>}
    </details>
  );
}
