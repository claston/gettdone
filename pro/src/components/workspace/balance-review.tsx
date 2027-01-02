import type { BalanceCheck, Conversion, Transaction } from "@/domain/workspace";
import { formatCurrency, hasFieldNotice } from "@/domain/workspace";
import {
  genericTextGuidance,
  hasBalanceMismatch,
  historyReview,
  reviewLabel,
  visibleRowWarnings,
  statementNotices,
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
            Saldo calculado: <strong>{money(check.expectedBalance)}</strong>.
            Saldo informado: <strong>{money(check.reportedBalance)}</strong>.
          </p>
          <p>
            Diferença (informado − calculado):{" "}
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
  conversion: Pick<
    Conversion,
    | "transactions"
    | "reviewWarnings"
    | "excludedRows"
    | "ocrBalanceMatches"
    | "partialStatement"
    | "reviewGuidance"
    | "originalReviewGuidance"
    | "statementBalanceCheck"
  >;
}) {
  const rows = conversion.transactions.filter(
    (row) =>
      !row.isDeleted &&
      row.warningTypes?.includes("balance_consistency_failed"),
  );
  const warnings =
    conversion.reviewWarnings ??
    conversion.transactions.flatMap((row) => row.warningTypes ?? []);
  const notices = [...statementNotices].filter((code) =>
    warnings.includes(code),
  );
  const excluded = conversion.excludedRows;
  const partial = Boolean(excluded);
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
  const intervalWarning = conversion.transactions.some((row) =>
    !row.isDeleted && row.warningTypes?.includes("position_interval_mismatch"));
  const balanceWarning = Boolean(
    rows.length ||
    intervalWarning ||
    warnings.includes("printed_totals_differ_from_extracted_movements") ||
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
    conversion.reviewGuidance?.category !== "financial_discrepancy" &&
    !balanceWarning &&
    !blockWarning &&
    !conversion.partialStatement &&
    !partial &&
    !controlsUnavailable &&
    !changedAmounts;
  const reviewGuidance =
    !changedAmounts &&
    (!balanceWarning ||
      conversion.reviewGuidance?.category === "financial_discrepancy") &&
    !(
      conversion.reviewGuidance?.category === "information" &&
      (blockWarning ||
        partial ||
        conversion.partialStatement ||
        controlWarning ||
        controlsUnavailable ||
        structureWarning ||
        periodWarning)
    )
      ? conversion.reviewGuidance
      : null;
  const previous =
    conversion.originalReviewGuidance ?? conversion.reviewGuidance;
  const original =
    !reviewGuidance && previous?.category !== "information" ? previous : null;
  const history = historyReview(conversion);
  const discrepancy = balanceWarning || reviewGuidance?.category === "financial_discrepancy";
  const showHistory = history.count > 0 && !discrepancy;
  const replaceGeneric = history.onlyHistory && genericTextGuidance(reviewGuidance);
  if (
    !showHistory &&
    !partial &&
    !notices.length &&
    !original &&
    !reviewGuidance &&
    !rows.length &&
    !intervalWarning &&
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
      {changedAmounts &&
        "A comparação usa os valores da última conferência registrada. Confira o resultado após salvar. "}
      Compare com o PDF. Mantenha os dados corretos, mesmo se o saldo não conferir.
      Não ajuste um valor só para fechar a diferença.
    </p>
  );
  return (
    <div
      className={`page-sync-notice balance-review-notice${discrepancy ? " has-discrepancy" : history.onlyText || reviewGuidance?.category === "information" ? " is-information" : ""}`}
      role="status"
      aria-label="Conferência do documento"
      tabIndex={0}
    >
      {partial && (
        <p>
          <strong>
            {excluded === 1
              ? "Uma linha ficou de fora da leitura."
              : `${excluded} linhas ficaram de fora da leitura.`}
          </strong>{" "}
          Os totais podem estar incompletos. Confira o PDF antes de baixar.
        </p>
      )}
      {(summaryWarning || conversion.statementBalanceCheck) && (
        <p>
          <strong>
            Saldo final não confere com o saldo de abertura e os lançamentos.
          </strong>
        </p>
      )}
      {conversion.statementBalanceCheck && (
        <>
          <div className="review-comparison">
            <p>
              Saldo calculado:{" "}
              <strong>
                {money(conversion.statementBalanceCheck.expectedBalance)}
              </strong>
            </p>
            <p>
              Saldo informado:{" "}
              <strong>
                {money(conversion.statementBalanceCheck.reportedBalance)}
              </strong>
            </p>
            <p>
              Diferença (informado − calculado):{" "}
              <strong>
                {difference(conversion.statementBalanceCheck.difference)}
              </strong>
            </p>
          </div>
          {guidance}
        </>
      )}
      {showHistory && (
        <p className="review-guidance history-guidance">
          <strong>
            {history.onlyHistory ? "Histórico a conferir em " : "Aviso só no histórico em "}
            {history.count}{history.total > history.count && ` de ${history.total}`}{" "}
            {history.total === 1 ? "lançamento" : "lançamentos"}
          </strong>
          A leitura automática pode confundir letras e números. Antes de exportar,
          confira no PDF {history.count === 1
            ? "a descrição marcada com “?”. Se estiver correta, mantenha o texto original."
            : "as descrições marcadas com “?”. Se estiverem corretas, mantenha os textos originais."}
        </p>
      )}
      {reviewGuidance && !replaceGeneric && (
        <p className="review-guidance">
          <strong>{reviewGuidance.title}</strong> {reviewGuidance.message}
        </p>
      )}
      {original && (
        <p className="original-guidance">
          <strong>Leitura original · {original.title}</strong>{" "}
          {original.message} Esta orientação se refere à leitura original.
          Confira a versão atual no PDF.
        </p>
      )}
      {notices.map((code) => (
        <p key={code}>{reviewWarningText([code])}</p>
      ))}
      {manualReview &&
        !partial &&
        !notices.length &&
        !original &&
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
          {conversion.transactions.some(hasFieldNotice) && " Os campos destacados ainda precisam de conferência."}
        </p>
      )}
      {controlWarning && (
        <p>
          Confira os saldos no PDF. A leitura automática pode ter confundido os
          números usados na comparação. Mesmo se a soma conferir, compare os
          saldos com o original.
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
          A organização de algumas linhas precisa de conferência no PDF.
          Verifique se cada data e valor acompanha o histórico certo.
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
      {balanceWarning &&
        !notices.length &&
        !reviewGuidance &&
        !conversion.statementBalanceCheck && (
          <strong>Saldos precisam de conferência.</strong>
        )}{" "}
      {rows.length > 0 && (
        <span>
          {rows.length}{" "}
          {rows.length === 1
            ? "lançamento com saldo divergente"
            : "lançamentos com saldo divergente"}
          .{" "}
          {rows.every((row) => row.balanceCheck)
            ? "Abra o aviso na linha para ver a comparação."
            : "Confira os valores e os saldos dessas linhas no PDF."}
        </span>
      )}
      {financialWarning &&
        reviewGuidance?.category !== "financial_discrepancy" && (
          <p>
            Os controles financeiros do extrato não fecharam com os lançamentos
            convertidos.
          </p>
        )}
      {intervalWarning && !reviewGuidance && (
        <p>A variação dos saldos não confere com os lançamentos do intervalo marcado.
          Confira o trecho completo no PDF.</p>
      )}
      {conversion.statementBalanceCheck && (
        <details>
          <summary>Ver cálculo do saldo final</summary>
          <BalanceEquation
            check={conversion.statementBalanceCheck}
            statement
            showResult={false}
          />
        </details>
      )}
      {balanceWarning &&
        !conversion.statementBalanceCheck &&
        (!reviewGuidance || changedAmounts) &&
        guidance}
    </div>
  );
}

export function TransactionReviewNote({
  transaction,
  onShowReference,
  inlineHistory = false,
  nextNotice,
}: {
  transaction: Transaction;
  onShowReference?(): void;
  inlineHistory?: boolean;
  nextNotice?: React.ReactNode;
}) {
  const warnings = visibleRowWarnings(transaction.warningTypes ?? []);
  if (!warnings.length && !hasFieldNotice(transaction)) return null;
  const mismatch = hasBalanceMismatch(warnings);
  const check = warnings.includes("balance_consistency_failed")
    ? transaction.balanceCheck
    : undefined;
  const remaining = warnings.filter((code) =>
    !check || code !== "balance_consistency_failed");
  const labels = [...new Set(warnings.filter((code) =>
    !hasBalanceMismatch([code])).map(reviewLabel))];
  const page = transaction.sourcePage && transaction.sourcePage > 0
    ? ` · Pág. ${transaction.sourcePage}` : "";
  return (
    <details
      id={`review-${transaction.id}`}
      className={`transaction-review-note${inlineHistory ? " history-inline" : ""}`}
      onToggle={({ currentTarget: note }) => {
        if (!note.open) return;
        const grid = note.closest(".table-scroll");
        const bottom = grid?.getBoundingClientRect().bottom ?? window.innerHeight;
        if (note.getBoundingClientRect().bottom > Math.min(bottom, window.innerHeight)) {
          note.scrollIntoView?.({ block: "start" });
        }
      }}
    >
      {inlineHistory ? (
        <summary aria-label={`Histórico a conferir${page}`}>?</summary>
      ) : (
        <summary>
        {transaction.isDeleted && "Leitura original · "}
        {mismatch && (
          <strong>
            {warnings.includes("balance_consistency_failed") &&
              "Saldo não confere"}
            {check && <> · diferença <span>{difference(check.difference)}</span></>}
            {warnings.includes("position_interval_mismatch") &&
              (warnings.includes("balance_consistency_failed") ? " · " : "") +
                reviewLabel("position_interval_mismatch")}
          </strong>
        )}
        {mismatch && labels.length > 0 && " · "}
        {labels.join(" · ")}
        {!warnings.length && "Lançamento a conferir"}
          {page && <small>{page}</small>}
        </summary>
      )}
      {inlineHistory && (
        <div className="history-explanation">
          <p>
            <strong>Histórico a conferir{page}</strong>{" "}
            {reviewWarningText(warnings)}
          </p>
          {nextNotice}
        </div>
      )}
      {check && (
        <>
          <BalanceEquation check={check} />
          <p>Confira o lançamento e os saldos de referência no PDF. Se coincidirem,
            mantenha os dados originais. Não ajuste um valor só para fechar a diferença.</p>
          {onShowReference && (
            <button type="button" onClick={onShowReference}>
              Ver lançamento de referência
            </button>
          )}
        </>
      )}
      {!inlineHistory && (remaining.length > 0 || !warnings.length) && (
        <p>{reviewWarningText(remaining)}</p>
      )}
    </details>
  );
}
