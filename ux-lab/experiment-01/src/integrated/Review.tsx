import { useState, type Dispatch, type SetStateAction } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Check,
  Plus,
} from "lucide-react";
import { Modal } from "../Modal";
import { PdfPreview } from "../PdfPreview";
import { download } from "./files";
import {
  originalBlob,
  previewFile,
  ofxOriginal,
  convertedDownload,
} from "./documents";
import {
  accountLabel,
  companyName,
  dateLabel,
  money,
  numericMoney,
  parseMoney,
  originalRows,
  sourceTemplates,
  preparationRows,
  preparationDifference,
  editPreparedRow,
  reviewPreparation,
  importProblem,
  addAccount,
  kindNames,
  type FinanceState,
  type LabFile,
} from "./model";
export type SetState = Dispatch<SetStateAction<FinanceState>>;

export function Original({ file, rowId }: { file: LabFile; rowId?: string }) {
  const source = sourceTemplates.find((s) => s.id === file.sourceId),
    rows = originalRows.filter((r) => r.sourceId === source?.id),
    row = rows.find((r) => r.id === rowId);
  const page =
    Math.floor(
      Math.max(
        0,
        rows.findIndex((r) => r.id === rowId),
      ) / 18,
    ) + 1;
  return (
    <div className="e2-original">
      <header>
        <span title={file.name}>
          <FileText size={15} />
          {file.name}
        </span>
        <button
          className="ef-icon-button"
          aria-label="Baixar original"
          onClick={() => download(originalBlob(file), file.name)}
        >
          <Download size={17} />
        </button>
      </header>
      {row && (
        <div className="e2-source-excerpt">
          <span>No extrato original · {dateLabel(row.date)}</span>
          <strong>{money(row.originalAmount)}</strong>
          <small>{row.originalDescription}</small>
        </div>
      )}
      {source?.format === "OFX" ? (
        <div className="e2-ofx-original">
          <p>Extrato original · OFX</p>
          <dl>
            <dt>Saldo inicial</dt>
            <dd>{money(source.opening)}</dd>
            <dt>Saldo final</dt>
            <dd>{money(source.closing)}</dd>
          </dl>
          <table>
            <thead>
              <tr>
                <th>Data</th>
                <th>Descrição original</th>
                <th>Valor</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{dateLabel(r.date)}</td>
                  <td>{r.originalDescription}</td>
                  <td className="ef-number">{money(r.originalAmount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <details>
            <summary>Conteúdo do arquivo</summary>
            <pre>{ofxOriginal(file)}</pre>
          </details>
        </div>
      ) : file.mime?.startsWith("image/") ? (
        <img
          className="e2-original-image"
          src={file.originalData}
          alt={`Original de ${file.name}`}
        />
      ) : file.originalData && file.mime !== "application/pdf" ? (
        <div className="e2-no-preview">
          <FileText size={32} />
          <p>A visualização deste formato não está disponível.</p>
          <button
            className="ef-button"
            onClick={() => download(originalBlob(file), file.name)}
          >
            Baixar original
          </button>
        </div>
      ) : (
        <PdfPreview
          key={`${file.fingerprint}-${page}`}
          doc={previewFile(file)}
          initialPage={page}
        />
      )}
    </div>
  );
}

export function Review({
  state,
  setState,
  id,
  close,
  importFiles,
  openFinance,
}: {
  state: FinanceState;
  setState: SetState;
  id: string;
  close: () => void;
  importFiles: (ids: string[]) => void;
  openFinance: (id: string) => void;
}) {
  const file = state.files.find((f) => f.id === id)!,
    prep = state.preparations[id],
    source = sourceTemplates.find((f) => f.id === prep.sourceId)!,
    rows = preparationRows(state, id);
  const [tab, setTab] = useState<"data" | "original">("data"),
    [active, setActive] = useState(rows[0]?.id),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const converted = state.conversionIds.filter((id) => state.preparations[id]),
    index = converted.indexOf(id),
    imported = state.imported.includes(source.id),
    difference = preparationDifference(state, id);
  const save = (
    rowId: string,
    patch: { description?: string; amount?: number },
  ) => {
    try {
      setState(editPreparedRow(state, id, rowId, patch));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const confirm = (next: boolean) => {
    try {
      const reviewed = reviewPreparation(state, id);
      setState({
        ...reviewed,
        reviewId:
          next && index < converted.length - 1 ? converted[index + 1] : null,
      });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const exportFile = async (format: "ofx" | "xlsx" | "csv") => {
    setBusy(true);
    try {
      const f = await convertedDownload(state, [id], format);
      download(f.blob, f.name);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title="Revisão de extratos"
      className="ef-dialog e2-review"
      onClose={close}
    >
      <div className="e2-review-toolbar">
        <div>
          <strong>{file.name}</strong>
          <span>
            {dateLabel(source.from)} a {dateLabel(source.to)} · {rows.length}{" "}
            movimentações
          </span>
        </div>
        <div className="e2-review-navigation">
          <button
            className="ef-icon-button"
            aria-label="Extrato anterior"
            disabled={index <= 0}
            onClick={() =>
              setState((s) => ({ ...s, reviewId: converted[index - 1] }))
            }
          >
            <ChevronLeft size={18} />
          </button>
          <span>
            {index >= 0 ? `${index + 1} de ${converted.length}` : "Extrato"}
          </span>
          <button
            className="ef-icon-button"
            aria-label="Próximo extrato"
            disabled={index < 0 || index >= converted.length - 1}
            onClick={() =>
              setState((s) => ({ ...s, reviewId: converted[index + 1] }))
            }
          >
            <ChevronRight size={18} />
          </button>
        </div>
      </div>
      <div className="e2-mobile-tabs">
        <button
          className={tab === "data" ? "active" : ""}
          onClick={() => setTab("data")}
        >
          Dados extraídos
        </button>
        <button
          className={tab === "original" ? "active" : ""}
          onClick={() => setTab("original")}
        >
          Original
        </button>
      </div>
      {error && (
        <p role="alert" className="ef-alert">
          {error}
        </p>
      )}
      <div className={`e2-review-split show-${tab}`}>
        <section className="e2-extracted">
          <div className="e2-review-identification">
            <strong>{companyName(prep.companyId, state)}</strong>
            <span>{accountLabel(prep.accountId, state)}</span>
            <small>
              A identificação para o Financeiro pode ser ajustada na prévia de
              importação.
            </small>
          </div>
          {imported ? (
            <p className="e2-info">
              Já importado. Esta consulta preserva as correções feitas no
              Financeiro.{" "}
              <button className="ef-link" onClick={() => openFinance(id)}>
                Ver movimentações importadas
              </button>
            </p>
          ) : difference !== 0 ? (
            <p className="ef-alert" role="status">
              <strong>Diferença de {money(difference)}.</strong> Compare os
              valores com o original antes de importar.
              {id === "flora-correcao" &&
                rows[0]?.amount !== rows[0]?.originalAmount &&
                " A primeira linha deste exemplo precisa de correção."}
            </p>
          ) : (
            <p className="e2-check">
              <Check size={15} /> Saldo inicial e movimentações correspondem ao
              saldo final do extrato.
            </p>
          )}
          <dl className="e2-review-balances">
            <div>
              <dt>Saldo inicial</dt>
              <dd>{money(source.opening)}</dd>
            </div>
            <div>
              <dt>Saldo calculado</dt>
              <dd>{money(source.closing + difference)}</dd>
            </div>
            <div>
              <dt>Saldo final original</dt>
              <dd>{money(source.closing)}</dd>
            </div>
          </dl>
          <div className="e2-review-table-scroll">
            <table className="e2-review-table">
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Descrição extraída</th>
                  <th>Valor (R$)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr
                    key={`${id}-${r.id}`}
                    className={active === r.id ? "active" : ""}
                    onClick={() => setActive(r.id)}
                  >
                    <td>
                      {dateLabel(r.date).slice(0, 5)}
                      <small>{i + 1}</small>
                    </td>
                    <td>
                      {imported ? (
                        r.description
                      ) : (
                        <input
                          aria-label={`Descrição da linha ${i + 1}`}
                          defaultValue={r.description}
                          onBlur={(e) => {
                            if (!e.target.value.trim()) {
                              e.target.value = r.description;
                              setError(
                                "A descrição vazia não foi salva. O texto anterior foi mantido.",
                              );
                            } else if (e.target.value !== r.description)
                              save(r.id, { description: e.target.value });
                          }}
                        />
                      )}
                    </td>
                    <td>
                      {imported ? (
                        money(r.amount)
                      ) : (
                        <input
                          key={`${id}-${r.id}-amount`}
                          aria-label={`Valor da linha ${i + 1}`}
                          inputMode="decimal"
                          defaultValue={numericMoney(r.amount)}
                          readOnly={r.transfer}
                          onBlur={(e) => {
                            const amount = parseMoney(e.target.value);
                            if (amount !== r.amount) {
                              if (!Number.isFinite(amount) || amount === 0) {
                                setError(`Revise o valor da linha ${i + 1}.`);
                                e.target.value = numericMoney(r.amount);
                              } else save(r.id, { amount });
                            }
                          }}
                        />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="e2-note">
            As correções alteram os dados extraídos. O arquivo original
            permanece preservado. Transferências conhecidas mantêm seu valor.
          </p>
        </section>
        <section className="e2-review-original">
          <Original file={file} rowId={active} />
        </section>
      </div>
      <footer className="e2-review-footer">
        <details className="ef-popover e2-download">
          <summary
            className={`ef-button ${state.returnTo ? "" : "ef-primary"}`}
          >
            <Download size={16} /> Baixar conversão
          </summary>
          <div className="ef-popover-body">
            {(["ofx", "xlsx", "csv"] as const).map((format) => (
              <button
                key={format}
                disabled={busy}
                onClick={() => void exportFile(format)}
              >
                {format === "xlsx" ? "Excel (.xlsx)" : format.toUpperCase()}
              </button>
            ))}
            <small>
              {difference !== 0
                ? "Há diferença nos valores. O OFX não inclui saldo final validado."
                : !prep.accountId
                  ? "O OFX usa conta não identificada; nenhum cadastro é necessário para baixar."
                  : "Baixar não importa os dados no Financeiro."}
            </small>
          </div>
        </details>
        <div>
          {!imported && (
            <button
              className="ef-button"
              disabled={difference !== 0}
              onClick={() => confirm(true)}
            >
              {index >= 0 && index < converted.length - 1
                ? "Confirmar revisão e próximo"
                : "Confirmar revisão"}
            </button>
          )}
          <button
            className={`ef-button ${state.returnTo ? "ef-primary" : ""}`}
            onClick={() => (imported ? openFinance(id) : importFiles([id]))}
          >
            {imported ? "Ver no Financeiro" : "Importar no Financeiro"}
          </button>
        </div>
      </footer>
    </Modal>
  );
}

export function ImportPreview({
  state,
  setState,
  ids,
  close,
  review,
  confirm,
}: {
  state: FinanceState;
  setState: SetState;
  ids: string[];
  close: () => void;
  review: (id: string) => void;
  confirm: (ids: string[], archive: boolean) => void;
}) {
  const [archive, setArchive] = useState(true),
    [accountFile, setAccountFile] = useState<string | null>(null),
    [bank, setBank] = useState(""),
    [number, setNumber] = useState(""),
    [error, setError] = useState("");
  const statements = ids.filter((id) => state.preparations[id]),
    support = ids.filter((id) => !state.preparations[id]);
  const ready = statements.filter((id) => !importProblem(state, id)),
    duplicates = statements.filter((id) =>
      state.imported.includes(state.preparations[id].sourceId),
    ),
    blocked = statements.filter(
      (id) => !ready.includes(id) && !duplicates.includes(id),
    );
  return (
    <Modal
      title="Importar no Financeiro"
      className="ef-dialog e2-import-preview"
      onClose={close}
    >
      <p className="e2-dialog-intro">
        Confira o destino dos extratos. Somente esta confirmação incorpora os
        dados ao Financeiro e guarda os originais em Documentos.
      </p>
      <div className="e2-import-table-wrap">
        <table className="e2-import-table">
          <thead>
            <tr>
              <th>Extrato / período</th>
              <th>Empresa e conta de destino</th>
              <th>Movimentações e saldos</th>
              <th>Resultado da conferência</th>
            </tr>
          </thead>
          <tbody>
            {statements.map((id) => {
              const f = state.files.find((f) => f.id === id)!,
                p = state.preparations[id],
                src = sourceTemplates.find((s) => s.id === p.sourceId)!,
                isDuplicate = duplicates.includes(id),
                problem = importProblem(state, id);
              return (
                <tr key={id} data-testid={`import-${id}`}>
                  <td>
                    <strong>{f.name}</strong>
                    <span>
                      {dateLabel(src.from)} a {dateLabel(src.to)}
                    </span>
                  </td>
                  <td data-label="Empresa e conta de destino">
                    <label className="e2-sr-only" htmlFor={`company-${id}`}>
                      Empresa para {f.name}
                    </label>
                    <select
                      id={`company-${id}`}
                      disabled={isDuplicate}
                      value={p.companyId}
                      onChange={(e) =>
                        setState((s) => ({
                          ...s,
                          preparations: {
                            ...s.preparations,
                            [id]: {
                              ...p,
                              companyId: e.target.value,
                              accountId: "",
                            },
                          },
                        }))
                      }
                    >
                      <option value="">Selecionar empresa</option>
                      {state.clients.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.name}
                        </option>
                      ))}
                    </select>
                    <label className="e2-sr-only" htmlFor={`account-${id}`}>
                      Conta para {f.name}
                    </label>
                    <select
                      id={`account-${id}`}
                      disabled={isDuplicate}
                      value={p.accountId}
                      onChange={(e) =>
                        setState((s) => ({
                          ...s,
                          preparations: {
                            ...s.preparations,
                            [id]: { ...p, accountId: e.target.value },
                          },
                        }))
                      }
                    >
                      <option value="">Selecionar conta</option>
                      {state.accounts
                        .filter((a) => a.companyId === p.companyId)
                        .map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.bank} · {a.number}
                          </option>
                        ))}
                    </select>
                    {!isDuplicate && !p.accountId && (
                      <button
                        className="ef-link"
                        disabled={!p.companyId}
                        onClick={() => {
                          setAccountFile(id);
                          setBank("");
                          setNumber("");
                          setError("");
                        }}
                      >
                        <Plus size={13} /> Adicionar conta
                      </button>
                    )}
                  </td>
                  <td data-label="Movimentações e saldos">
                    <strong>
                      {preparationRows(state, id).length} movimentações
                    </strong>
                    <span>Inicial: {money(src.opening)}</span>
                    <span>Final: {money(src.closing)}</span>
                  </td>
                  <td data-label="Conferência">
                    <span
                      className={
                        problem
                          ? isDuplicate
                            ? "e2-muted"
                            : "e2-warning"
                          : "e2-success"
                      }
                    >
                      {problem || "Pronto para importar"}
                    </span>
                    {!isDuplicate && (
                      <button className="ef-link" onClick={() => review(id)}>
                        Abrir revisão
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {support.length > 0 && (
        <label className="e2-archive-option">
          <input
            type="checkbox"
            checked={archive}
            onChange={(e) => setArchive(e.target.checked)}
          />{" "}
          Guardar também {support.length}{" "}
          {support.length === 1 ? "documento de apoio" : "documentos de apoio"}{" "}
          em Documentos. Esses arquivos não geram movimentações.
        </label>
      )}
      <div className="e2-import-summary">
        <strong>
          {ready.length}{" "}
          {ready.length === 1 ? "extrato pronto" : "extratos prontos"} para
          importar
        </strong>
        {duplicates.length > 0 && (
          <span>
            {duplicates.length} já{" "}
            {duplicates.length === 1
              ? "importado será mantido"
              : "importados serão mantidos"}
            , sem duplicar ou substituir informações.
          </span>
        )}
        {blocked.length > 0 && (
          <span>
            {blocked.length}{" "}
            {blocked.length === 1 ? "extrato precisa" : "extratos precisam"} de
            ajuste e {blocked.length === 1 ? "ficará" : "ficarão"} fora desta
            importação.
          </span>
        )}
      </div>
      <footer className="e2-dialog-footer">
        <button className="ef-button" onClick={close}>
          Voltar
        </button>
        <button
          className="ef-button ef-primary"
          disabled={!ready.length && !(archive && support.length)}
          onClick={() => confirm(ready, archive)}
        >
          {ready.length
            ? `Importar ${ready.length} ${ready.length === 1 ? "extrato" : "extratos"}`
            : "Guardar documentos de apoio"}
        </button>
      </footer>
      {accountFile && (
        <Modal
          title="Adicionar conta bancária"
          className="ef-dialog e2-small-dialog"
          onClose={() => setAccountFile(null)}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              try {
                const result = addAccount(
                  state,
                  state.preparations[accountFile].companyId,
                  bank,
                  number,
                );
                setState({
                  ...result.state,
                  preparations: {
                    ...result.state.preparations,
                    [accountFile]: {
                      ...result.state.preparations[accountFile],
                      accountId: result.accountId,
                    },
                  },
                });
                setAccountFile(null);
              } catch (e) {
                setError((e as Error).message);
              }
            }}
          >
            <p>
              {companyName(state.preparations[accountFile].companyId, state)}
            </p>
            <label>
              Banco
              <input
                required
                value={bank}
                onChange={(e) => setBank(e.target.value)}
              />
            </label>
            <label>
              Número da conta
              <input
                required
                value={number}
                onChange={(e) => setNumber(e.target.value)}
              />
            </label>
            <p className="e2-note">
              Use as informações do extrato original. Adicionar a conta não
              importa movimentos.
            </p>
            {error && <p role="alert">{error}</p>}
            <button className="ef-button ef-primary" type="submit">
              Adicionar e selecionar
            </button>
          </form>
        </Modal>
      )}
    </Modal>
  );
}

export function FileStatus({
  state,
  file,
}: {
  state: FinanceState;
  file: LabFile;
}) {
  if (file.sourceId && state.imported.includes(file.sourceId))
    return <span className="e2-status e2-imported">No Financeiro</span>;
  if (file.kind !== "statement" || !file.sourceId)
    return (
      <span className="e2-muted">
        {file.sourceId ? kindNames[file.kind] : "Somente documento"}
      </span>
    );
  if (!state.preparations[file.id])
    return <span className="e2-muted">Não preparado</span>;
  const difference = preparationDifference(state, file.id);
  return (
    <span className={difference ? "e2-status e2-needs-review" : "e2-status"}>
      {difference
        ? `Diferença de ${money(difference)}`
        : state.preparations[file.id].reviewed
          ? "Revisado"
          : "Convertido"}
    </span>
  );
}
