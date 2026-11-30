import { useState } from "react";
import {
  AlertCircle,
  ArrowLeftRight,
  Check,
  ChevronRight,
  CornerUpLeft,
  FileText,
  History,
  Link2,
  Pencil,
  RotateCcw,
  X,
} from "lucide-react";
import { Modal } from "../Modal";
import { Origin } from "./Origin";
import {
  addRelation,
  companies,
  companyName,
  decideRelation,
  followInvoice,
  identifyDocument,
  money,
  monthName,
  natureNames,
  periods,
  related,
  remainingInvoice,
  resolveDuplicate,
  reviewEntity,
  sourceAmount,
  undoCorrection,
  undoRelationCorrection,
  updateMovement,
  updateRelation,
  type CentralState,
  type Entity,
  type FinancialDoc,
  type Movement,
  type Nature,
  type Relation,
} from "./model";

type Props = {
  state: CentralState;
  setState: (state: CentralState) => void;
  open: (entity: Entity) => void;
  close: () => void;
  next: () => void;
  back: () => void;
};
const decimal = (amount: number) => (amount / 100).toFixed(2).replace(".", ",");
const parseAmount = (text: string) =>
  text.trim() ? Math.round(Number(text.replace(",", ".")) * 100) : NaN;
export const docType = (d: FinancialDoc) =>
  d.type === "invoice"
    ? "Nota fiscal"
    : d.type === "receipt"
      ? "Comprovante"
      : "Relatório";
export const entityLabel = (s: CentralState, entity: Entity) =>
  entity.kind === "movement"
    ? (s.movements.find((m) => m.id === entity.id)?.description ?? "")
    : (s.documents.find((d) => d.id === entity.id)?.name ?? "");

export function Investigation({
  state,
  setState,
  open,
  close,
  next,
  back,
}: Props) {
  const entity = state.selected!;
  const movement =
    entity.kind === "movement"
      ? state.movements.find((m) => m.id === entity.id)!
      : null;
  const document =
    entity.kind === "document"
      ? state.documents.find((d) => d.id === entity.id)!
      : null;
  const item = movement ?? document!;
  const [section, setSection] = useState<"information" | "origin" | "history">(
    "information",
  );
  const [origin, setOrigin] = useState({
    sourceId: item.sourceId,
    lineId: item.lineId,
  });
  const [editing, setEditing] = useState(false);
  const [manual, setManual] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [client, setClient] = useState(item.clientId);
  const [month, setMonth] = useState(item.month);
  const currentRelations = related(state, entity);
  const active = currentRelations.filter((r) => r.status !== "rejected");
  const rejected = currentRelations.filter((r) => r.status === "rejected");
  const histories = state.history.filter((h) => h.keys.includes(entity.id));
  const difference = movement
    ? movement.amount - sourceAmount(state, movement)
    : 0;
  const source = state.sources.find((s) => s.id === origin.sourceId)!;
  const run = (action: () => CentralState, message: string) => {
    try {
      setState(action());
      setNotice(message);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const showOrigin = (other: Movement | FinancialDoc) => {
    setOrigin({ sourceId: other.sourceId, lineId: other.lineId });
    setSection("origin");
  };
  const queueIndex = state.queue.findIndex((e) => e.id === entity.id);
  const report = active
    .map((r) => state.documents.find((d) => d.id === r.documentId))
    .find((d) => d?.fee !== undefined);
  const reportRelation = currentRelations.find(
    (r) => r.documentId === report?.id,
  );
  const note = (value: string) =>
    setState({
      ...state,
      movements: state.movements.map((m) =>
        m.id === entity.id ? { ...m, note: value } : m,
      ),
      documents: state.documents.map((d) =>
        d.id === entity.id ? { ...d, note: value } : d,
      ),
    });
  return (
    <Modal
      title="Investigar informação"
      onClose={close}
      className="d-investigation d-modal"
    >
      <header className="d-investigation-top">
        <div>
          {state.trail.length > 0 ? (
            <button className="d-back-link" onClick={back}>
              <CornerUpLeft size={15} /> Voltar à investigação
            </button>
          ) : (
            <span className="d-overline">
              {companyName(item.clientId)} · {monthName(item.month)}
            </span>
          )}
          <h2>
            {movement
              ? "Entender esta movimentação"
              : "Investigar este documento"}
          </h2>
        </div>
        <div className="inline-actions">
          {state.queue.length > 1 && (
            <span className="secondary">
              {queueIndex + 1} de {state.queue.length}
            </span>
          )}
          <button
            className="icon-button"
            aria-label="Fechar investigação"
            onClick={close}
          >
            <X size={20} />
          </button>
        </div>
      </header>
      <div
        className={`d-investigation-layout ${section === "origin" ? "origin-expanded" : ""}`}
      >
        <main className="d-investigation-main">
          <div className="d-investigation-hero">
            <span className="d-kind">
              {movement
                ? movement.amount < 0
                  ? "Saída bancária"
                  : "Entrada bancária"
                : docType(document!)}
            </span>
            <strong className="d-investigation-amount">
              {money(item.amount)}
            </strong>
            <h3>{entityLabel(state, entity)}</h3>
            <p>
              {item.date.split("-").reverse().join("/")}{" "}
              {movement ? `· ${movement.account}` : `· ${document!.supplier}`}
            </p>
            <div className="d-state-line">
              <span
                className={`d-badge ${item.reviewed ? "confirmed" : "extracted"}`}
              >
                {item.reviewed ? <Check size={13} /> : <FileText size={13} />}{" "}
                {item.reviewed ? "Campos revisados" : "Informação extraída"}
              </span>
              <button onClick={() => showOrigin(item)} className="d-text-link">
                Ver origem
              </button>
              {movement && (
                <button
                  className="d-text-link"
                  onClick={() => setEditing(!editing)}
                >
                  <Pencil size={13} /> Corrigir informação
                </button>
              )}
            </div>
          </div>
          <nav
            className="d-investigation-tabs"
            aria-label="Seções da investigação"
          >
            {(
              [
                { id: "information", label: "Informações relacionadas" },
                { id: "origin", label: "Origem" },
                {
                  id: "history",
                  label: `Histórico${histories.length ? ` · ${histories.length}` : ""}`,
                },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                className={section === tab.id ? "active" : ""}
                onClick={() => setSection(tab.id)}
              >
                {tab.label}
              </button>
            ))}
          </nav>
          {section === "origin" ? (
            <div className="d-inline-origin">
              <Origin
                key={`${source.id}-${origin.lineId}`}
                source={source}
                lineId={origin.lineId}
              />
            </div>
          ) : section === "history" ? (
            <section className="d-history">
              <h3>O que mudou e por quê</h3>
              <p className="d-muted">
                As alterações não substituem o documento original.
              </p>
              {!histories.length && (
                <div className="d-empty-small">
                  <History size={23} />
                  <p>
                    Nenhuma alteração sua nesta informação. O estado inicial faz
                    parte da demonstração.
                  </p>
                </div>
              )}
              <ol>
                {[...histories].reverse().map((h) => (
                  <li key={h.id}>
                    <span className="d-history-dot" />
                    <div>
                      <strong>{h.title}</strong>
                      <time>{new Date(h.time).toLocaleString("pt-BR")}</time>
                      <p>{h.detail}</p>
                      {h.before && (
                        <details>
                          <summary>Ver informação anterior</summary>
                          <p>
                            {h.before.date} · {h.before.description} ·{" "}
                            {money(h.before.amount)}
                          </p>
                        </details>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
              {movement && histories.some((h) => h.before && !h.reverted) && (
                <button
                  className="button secondary-button"
                  onClick={() =>
                    run(
                      () => undoCorrection(state, movement.id),
                      "Correção desfeita. O histórico foi preservado.",
                    )
                  }
                >
                  <RotateCcw size={15} /> Desfazer última correção
                </button>
              )}
            </section>
          ) : (
            <div className="d-investigation-content">
              {!!difference && (
                <div className="d-warning" role="alert">
                  <AlertCircle size={18} />
                  <div>
                    <strong>Confira o valor extraído</strong>
                    <p>
                      Você tem {money(movement!.amount)}. O trecho original
                      mostra {money(sourceAmount(state, movement!))}. Verifique
                      a diferença de {money(Math.abs(difference))}.
                    </p>
                    <button
                      className="d-text-link"
                      onClick={() => {
                        setEditing(true);
                        setOrigin({
                          sourceId: item.sourceId,
                          lineId: item.lineId,
                        });
                      }}
                    >
                      Corrigir com base no original
                    </button>
                  </div>
                </div>
              )}
              {editing && movement && (
                <CorrectionForm
                  key={movement.id}
                  movement={movement}
                  cancel={() => setEditing(false)}
                  save={(patch, explanation) => {
                    try {
                      setState(
                        updateMovement(state, movement.id, patch, explanation),
                      );
                      setEditing(false);
                      setNotice(
                        "Correção salva. A origem e o valor anterior continuam disponíveis.",
                      );
                      setError("");
                    } catch (e) {
                      setError((e as Error).message);
                    }
                  }}
                />
              )}
              {document && (!document.clientId || !document.month) && (
                <section className="d-identification">
                  <h3>De quem é este documento?</h3>
                  <p>Compare com o cliente e o mês indicados no original.</p>
                  <div className="d-form-grid">
                    <label>
                      Cliente
                      <select
                        aria-label="Cliente da informação"
                        value={client}
                        onChange={(e) => setClient(e.target.value)}
                      >
                        <option value="">Escolher cliente</option>
                        {companies.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Mês
                      <select
                        aria-label="Mês da informação"
                        value={month}
                        onChange={(e) => setMonth(e.target.value)}
                      >
                        <option value="">Escolher mês</option>
                        {periods.map((m) => (
                          <option key={m} value={m}>
                            {monthName(m)}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <button
                    className="button primary"
                    disabled={!client || !month}
                    onClick={() =>
                      run(
                        () =>
                          identifyDocument(state, document.id, client, month),
                        "Cliente e mês identificados. A origem foi preservada.",
                      )
                    }
                  >
                    Confirmar identificação
                  </button>
                </section>
              )}
              {document?.duplicate && (
                <div className="d-warning">
                  <AlertCircle size={18} />
                  <div>
                    <strong>
                      {document.duplicate === "suspected"
                        ? "Este arquivo pode ser uma cópia"
                        : document.duplicate === "copy"
                          ? "Cópia preservada fora da seleção de dados"
                          : "Mantido como documento distinto"}
                    </strong>
                    <p>
                      Valor, favorecido e data coincidem com o comprovante
                      E1250-05. Compare os originais antes de decidir.
                    </p>
                    <button
                      className="d-text-link"
                      onClick={() =>
                        showOrigin(
                          state.documents.find(
                            (d) => d.id === "receipt-supplier",
                          )!,
                        )
                      }
                    >
                      Comparar com o comprovante anterior
                    </button>
                    <div className="d-action-row">
                      {document.duplicate === "suspected" ? (
                        <>
                          <button
                            className="button secondary-button"
                            onClick={() =>
                              run(
                                () =>
                                  resolveDuplicate(
                                    state,
                                    document.id,
                                    "distinct",
                                  ),
                                "Documento mantido como distinto.",
                              )
                            }
                          >
                            Manter como distinto
                          </button>
                          <button
                            className="button secondary-button"
                            onClick={() =>
                              run(
                                () =>
                                  resolveDuplicate(state, document.id, "copy"),
                                "Cópia marcada. Nenhum original ou movimento foi excluído.",
                              )
                            }
                          >
                            Marcar como cópia
                          </button>
                        </>
                      ) : (
                        <button
                          className="d-text-link"
                          onClick={() =>
                            run(
                              () =>
                                resolveDuplicate(
                                  state,
                                  document.id,
                                  "suspected",
                                ),
                              "Decisão desfeita.",
                            )
                          }
                        >
                          Desfazer decisão sobre a cópia
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              )}
              {document?.type === "invoice" && (
                <section className="d-invoice-coverage">
                  <div>
                    <span>Valor da nota</span>
                    <strong>{money(document.amount)}</strong>
                  </div>
                  <div>
                    <span>Em pagamentos relacionados</span>
                    <strong>
                      {money(
                        document.amount - remainingInvoice(state, document.id),
                      )}
                    </strong>
                  </div>
                  {remainingInvoice(state, document.id) > 0 ? (
                    <>
                      <div className="remaining">
                        <span>Ainda sem relação conhecida</span>
                        <strong>
                          {money(remainingInvoice(state, document.id))}
                        </strong>
                      </div>
                      <p>
                        Esse valor não indica atraso ou inadimplência. Outros
                        pagamentos podem não estar nesta base.
                      </p>
                      {remainingInvoice(state, document.id) <
                        document.amount && (
                        <button
                          className="d-text-link"
                          onClick={() =>
                            run(
                              () =>
                                followInvoice(
                                  state,
                                  document.id,
                                  !document.following,
                                ),
                              document.following
                                ? "Acompanhamento desfeito."
                                : "Anotado para acompanhar. O valor não relacionado permanece visível.",
                            )
                          }
                        >
                          {document.following
                            ? "Desfazer acompanhamento"
                            : "Manter em acompanhamento"}
                        </button>
                      )}
                      {document.following && (
                        <span className="d-badge confirmed">
                          Em acompanhamento
                        </span>
                      )}
                    </>
                  ) : (
                    <p>
                      O valor da nota está relacionado a pagamentos conhecidos.
                      Isso não equivale a conciliação.
                    </p>
                  )}
                </section>
              )}
              {report && (
                <section className="d-equation">
                  <span className="d-overline">
                    {reportRelation?.status === "confirmed"
                      ? "EXPLICAÇÃO CONFIRMADA"
                      : "UMA POSSÍVEL EXPLICAÇÃO"}
                  </span>
                  <h4>Da venda ao valor recebido</h4>
                  <div>
                    <span>
                      <small>Venda no relatório</small>
                      <strong>{money(report.amount)}</strong>
                    </span>
                    <b>−</b>
                    <span>
                      <small>Taxa informada</small>
                      <strong>{money(report.fee!)}</strong>
                    </span>
                    <b>=</b>
                    <span>
                      <small>Crédito no extrato</small>
                      <strong>{money(report.amount - report.fee!)}</strong>
                    </span>
                  </div>
                  <p>
                    A taxa explica o líquido. Não criamos uma nova saída no
                    extrato.
                  </p>
                  <button
                    className="d-text-link"
                    onClick={() => showOrigin(report)}
                  >
                    Ver relatório que informa a taxa
                  </button>
                </section>
              )}
              <div className="d-section-heading">
                <h3>
                  {document
                    ? "Movimentações relacionadas"
                    : "O que pode explicar esta movimentação"}
                </h3>
                <span>{active.length || ""}</span>
              </div>
              {!active.length && (
                <div className="d-empty-small">
                  <Link2 size={22} />
                  <strong>
                    {document?.type === "invoice"
                      ? "Nenhuma movimentação conhecida para esta nota"
                      : "Nenhum apoio conhecido nesta base"}
                  </strong>
                  <p>
                    {document
                      ? "Uma nota fiscal não comprova, sozinha, que houve um pagamento. Você pode relacionar uma movimentação após verificar a origem."
                      : "Você pode verificar a origem, registrar uma anotação ou retomar quando novas informações chegarem. Isso não significa que falta um documento obrigatório."}
                  </p>
                </div>
              )}
              {active.map((r) => (
                <RelationCard
                  key={r.id}
                  relation={r}
                  entity={entity}
                  state={state}
                  open={open}
                  showOrigin={showOrigin}
                  undo={() =>
                    run(
                      () => undoRelationCorrection(state, r.id),
                      "Correção da relação desfeita.",
                    )
                  }
                  decide={(status) =>
                    run(
                      () => decideRelation(state, r.id, status),
                      status === "confirmed"
                        ? "Relação confirmada por você."
                        : status === "rejected"
                          ? "Sugestão rejeitada. Você pode restaurá-la."
                          : "Decisão desfeita; sugestão restaurada.",
                    )
                  }
                  save={(docId, amount) => {
                    try {
                      setState(updateRelation(state, r.id, docId, amount));
                      setNotice("Relação corrigida e confirmada por você.");
                      setError("");
                      return true;
                    } catch (e) {
                      setError((e as Error).message);
                      return false;
                    }
                  }}
                />
              ))}
              {!!rejected.length && (
                <details className="d-rejected">
                  <summary>
                    {rejected.length}{" "}
                    {rejected.length === 1
                      ? "sugestão rejeitada"
                      : "sugestões rejeitadas"}
                  </summary>
                  {rejected.map((r) => (
                    <RelationCard
                      key={r.id}
                      relation={r}
                      entity={entity}
                      state={state}
                      open={open}
                      showOrigin={showOrigin}
                      decide={() =>
                        run(
                          () => decideRelation(state, r.id, "suggested"),
                          "Sugestão restaurada.",
                        )
                      }
                      save={() => false}
                    />
                  ))}
                </details>
              )}
              {item.clientId && (
                <button
                  className="d-text-link d-add-relation"
                  onClick={() => setManual(!manual)}
                >
                  <Link2 size={15} />
                  {manual
                    ? "Cancelar nova relação"
                    : document
                      ? "Relacionar uma movimentação"
                      : "Relacionar outra informação"}
                </button>
              )}
              {manual && (
                <ManualRelation
                  state={state}
                  entity={entity}
                  onSave={(movementId, documentId, allocation) => {
                    try {
                      setState(
                        addRelation(state, movementId, documentId, allocation),
                      );
                      setManual(false);
                      setNotice("Relação criada e confirmada por você.");
                      setError("");
                    } catch (e) {
                      setError((e as Error).message);
                    }
                  }}
                />
              )}
              {movement && (
                <div className="d-nature">
                  <label>
                    Natureza da movimentação <span>opcional</span>
                    <select
                      aria-label="Natureza da movimentação"
                      value={movement.nature}
                      onChange={(e) =>
                        run(
                          () =>
                            updateMovement(
                              state,
                              movement.id,
                              { nature: e.target.value as Nature },
                              "Natureza informada após verificar o contexto.",
                            ),
                          "Natureza registrada. Nenhuma classificação fiscal foi realizada.",
                        )
                      }
                    >
                      {Object.entries(natureNames).map(([value, name]) => (
                        <option key={value} value={value}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <p>
                    Transferências entre contas não são tratadas como receita ou
                    despesa.
                  </p>
                </div>
              )}
              <label className="d-note">
                Anotação para continuar depois
                <textarea
                  aria-label="Anotação da investigação"
                  value={item.note}
                  placeholder="Registre uma dúvida ou o que já foi verificado…"
                  onChange={(e) => note(e.target.value)}
                />
                <small>Salva automaticamente neste navegador.</small>
              </label>
            </div>
          )}
        </main>
        {section !== "origin" && (
          <aside className="d-investigation-origin">
            <Origin
              key={`${source.id}-${origin.lineId}`}
              source={source}
              lineId={origin.lineId}
            />
          </aside>
        )}
      </div>
      {(notice || error) && (
        <div
          className={`d-feedback ${error ? "error" : ""}`}
          role={error ? "alert" : "status"}
        >
          {error ? <AlertCircle size={16} /> : <Check size={16} />}
          <span>{error || notice}</span>
          <button
            className="icon-button"
            aria-label="Fechar mensagem da investigação"
            onClick={() => {
              setNotice("");
              setError("");
            }}
          >
            <X size={14} />
          </button>
        </div>
      )}
      <footer className="d-investigation-footer">
        <span>Revisão de informações · não equivale a conciliação</span>
        <div className="inline-actions">
          {!item.reviewed &&
            !difference &&
            item.clientId &&
            item.month &&
            document?.duplicate !== "copy" && (
              <button
                className="button secondary-button"
                onClick={() =>
                  run(
                    () => reviewEntity(state, entity),
                    "Campos revisados. As relações permanecem como você definiu.",
                  )
                }
              >
                Marcar campos como revisados
              </button>
            )}
          <button className="button secondary-button" onClick={close}>
            Continuar depois
          </button>
          {state.queue.length > 1 && (
            <button className="button primary" onClick={next}>
              Próxima pendência <ChevronRight size={15} />
            </button>
          )}
        </div>
      </footer>
    </Modal>
  );
}

function RelationCard({
  relation: r,
  entity,
  state,
  open,
  showOrigin,
  decide,
  save,
  undo,
}: {
  relation: Relation;
  entity: Entity;
  state: CentralState;
  open: (e: Entity) => void;
  showOrigin: (e: Movement | FinancialDoc) => void;
  decide: (s: Relation["status"]) => void;
  save: (id: string, amount: number) => boolean;
  undo?: () => void;
}) {
  const [edit, setEdit] = useState(false);
  const [target, setTarget] = useState(r.documentId ?? "");
  const [amount, setAmount] = useState(decimal(r.allocation));
  const m = state.movements.find((m) => m.id === r.movementId)!;
  const d = state.documents.find((d) => d.id === r.documentId);
  const otherMovement = state.movements.find(
    (m) =>
      m.id === (entity.id === r.movementId ? r.targetMovementId : r.movementId),
  );
  const other = entity.kind === "document" ? m : (d ?? otherMovement!);
  const destination: Entity =
    "description" in other
      ? { kind: "movement", id: other.id }
      : { kind: "document", id: other.id };
  return (
    <article
      className={`d-relation ${r.status}`}
      aria-label={`Relação ${r.id}`}
    >
      <div className="d-relation-head">
        <span className="d-relation-icon">
          {r.type === "transfer" ? (
            <ArrowLeftRight size={19} />
          ) : (
            <FileText size={19} />
          )}
        </span>
        <div>
          <span className={`d-badge ${r.status}`}>
            {r.status === "suggested"
              ? r.weak
                ? "Evidência insuficiente"
                : "Sugestão · verificar"
              : r.status === "confirmed"
                ? "Confirmação humana"
                : "Sugestão rejeitada"}
          </span>
          <button className="d-related-title" onClick={() => open(destination)}>
            {entityLabel(state, destination)}
          </button>
          <small>
            {"supplier" in other ? other.supplier : other.account} ·{" "}
            {other.date.split("-").reverse().join("/")}
          </small>
        </div>
        <strong>{money(other.amount)}</strong>
      </div>
      <p>{r.explanation}</p>
      {r.type === "invoice" && (
        <div className="d-allocation">
          Valor relacionado a esta nota: <strong>{money(r.allocation)}</strong>
          {r.status !== "confirmed" && <span> · a confirmar</span>}
        </div>
      )}
      {r.type === "support" && (
        <div className="d-allocation">
          Documento de apoio. Seu valor não é somado novamente ao pagamento.
        </div>
      )}
      {r.type === "transfer" && (
        <div className="d-allocation">
          Os valores de saída e entrada são mantidos. Nenhuma receita ou despesa
          é presumida.
        </div>
      )}
      <details>
        <summary>Por que esta relação foi sugerida?</summary>
        <ul>
          {r.evidence.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      </details>
      <div className="d-relation-actions">
        <button className="d-text-link" onClick={() => showOrigin(other)}>
          Ver origem
        </button>
        <button className="d-text-link" onClick={() => open(destination)}>
          {destination.kind === "document"
            ? "Investigar documento"
            : "Investigar movimentação"}
        </button>
        <div className="d-relation-decisions">
          {r.status === "suggested" ? (
            <>
              <button
                className="d-text-link muted"
                onClick={() => decide("rejected")}
              >
                Rejeitar sugestão
              </button>
              <button
                className="button primary"
                onClick={() => decide("confirmed")}
              >
                <Check size={14} /> Confirmar relação
              </button>
            </>
          ) : (
            <button className="d-text-link" onClick={() => decide("suggested")}>
              <RotateCcw size={14} />
              {r.status === "rejected"
                ? "Restaurar sugestão"
                : "Desfazer confirmação"}
            </button>
          )}
        </div>
      </div>
      {r.type !== "transfer" && r.status !== "rejected" && (
        <button
          className="d-text-link d-relation-edit"
          onClick={() => setEdit(!edit)}
        >
          <Pencil size={12} />
          {edit ? "Cancelar edição" : "Corrigir relação"}
        </button>
      )}
      {undo &&
        state.history.some(
          (h) => h.beforeRelation?.id === r.id && !h.reverted,
        ) && (
          <button className="d-text-link d-relation-edit" onClick={undo}>
            <RotateCcw size={12} /> Desfazer correção da relação
          </button>
        )}
      {edit && (
        <div className="d-relation-form">
          <label>
            Documento relacionado
            <select
              aria-label={`Documento da relação ${r.id}`}
              value={target}
              onChange={(e) => setTarget(e.target.value)}
            >
              {state.documents
                .filter(
                  (doc) =>
                    doc.clientId === m.clientId && doc.duplicate !== "copy",
                )
                .map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.name} · {doc.supplier}
                  </option>
                ))}
            </select>
          </label>
          {state.documents.find((doc) => doc.id === target)?.type ===
            "invoice" && (
            <label>
              Valor relacionado à nota
              <input
                aria-label={`Valor da relação ${r.id}`}
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </label>
          )}
          <button
            className="button secondary-button"
            onClick={() => {
              if (save(target, parseAmount(amount))) setEdit(false);
            }}
          >
            Salvar relação corrigida
          </button>
        </div>
      )}
    </article>
  );
}

function CorrectionForm({
  movement,
  save,
  cancel,
}: {
  movement: Movement;
  save: (patch: Partial<Movement>, note: string) => void;
  cancel: () => void;
}) {
  const [amount, setAmount] = useState(decimal(movement.amount));
  const [date, setDate] = useState(movement.date);
  const [description, setDescription] = useState(movement.description);
  const [reason, setReason] = useState("");
  return (
    <form
      className="d-correction"
      onSubmit={(e) => {
        e.preventDefault();
        save({ amount: parseAmount(amount), date, description }, reason);
      }}
    >
      <h4>Corrigir informação extraída</h4>
      <div className="d-form-grid">
        <label>
          Data
          <input
            required
            aria-label="Data corrigida"
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </label>
        <label>
          Valor em R$
          <input
            required
            aria-label="Valor corrigido"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </label>
      </div>
      <label>
        Descrição
        <input
          required
          aria-label="Descrição corrigida"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      <label>
        O que você verificou? <span>opcional</span>
        <input
          aria-label="Motivo da correção"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="Ex.: valor confirmado no trecho do extrato"
        />
      </label>
      <div className="d-action-row">
        <button
          type="button"
          className="button secondary-button"
          onClick={cancel}
        >
          Cancelar
        </button>
        <button className="button primary" type="submit">
          Salvar correção
        </button>
      </div>
      <small>O original e a informação anterior continuarão disponíveis.</small>
    </form>
  );
}

function ManualRelation({
  state,
  entity,
  onSave,
}: {
  state: CentralState;
  entity: Entity;
  onSave: (m: string, d: string, allocation: number) => void;
}) {
  const m = state.movements.find((m) => m.id === entity.id);
  const d = state.documents.find((d) => d.id === entity.id);
  const [target, setTarget] = useState("");
  const [amount, setAmount] = useState(decimal(Math.abs((m ?? d)!.amount)));
  return (
    <div className="d-relation-form">
      <label>
        {m ? "Documento do mesmo cliente" : "Movimentação do mesmo cliente"}
        <select
          aria-label="Informação para relacionar"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        >
          <option value="">Escolher informação</option>
          {m
            ? state.documents
                .filter(
                  (doc) =>
                    doc.clientId === m.clientId && doc.duplicate !== "copy",
                )
                .map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.name} · {doc.supplier} · {money(doc.amount)}
                  </option>
                ))
            : state.movements
                .filter((row) => row.clientId === d!.clientId)
                .map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.description} · {money(row.amount)}
                  </option>
                ))}
        </select>
      </label>
      <label>
        Valor relacionado à nota, quando aplicável
        <input
          aria-label="Valor da nova relação"
          inputMode="decimal"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
        />
      </label>
      <button
        className="button primary"
        disabled={!target}
        onClick={() =>
          onSave(m?.id ?? target, d?.id ?? target, parseAmount(amount))
        }
      >
        Confirmar nova relação
      </button>
    </div>
  );
}
