"use client";
import { useEffect, useState } from "react";
import { centralService, importBlockers } from "@/data/central-service";
import {
  createOrganizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import { request, download, type Document } from "./api";
const organization = createOrganizationService();
export function Review({
  id,
  catalog,
  close,
  sent,
  onCatalog,
  onDirtyChange,
}: {
  id: string;
  catalog: OrganizationCatalog;
  close(): void;
  sent(id: string): void;
  onCatalog(): void;
  onDirtyChange?(dirty: boolean): void;
}) {
  const [doc, setDoc] = useState<Document | null>(null),
    [rows, setRows] = useState<Document["movements"]>([]),
    [client, setClient] = useState(""),
    [mapping, setMapping] = useState<Record<string, string>>({}),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [reason, setReason] = useState(""),
    [confirm, setConfirm] = useState(false),
    [original, setOriginal] = useState(""),
    [originalError, setOriginalError] = useState(""),
    [originalText, setOriginalText] = useState(""),
    [mobileOriginal, setMobileOriginal] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    request<Document>(
      `/api/pro/document-work/${encodeURIComponent(id)}`,
      undefined,
      abort.signal,
    )
      .then((d) => {
        setDoc(d);
        setRows(d.movements);
        setClient(d.client_id ?? "");
        setMapping(
          Object.fromEntries(
            d.movements.map((r) => [r.id, r.account_id ?? ""]),
          ),
        );
        setError("");
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, [id]);
  useEffect(() => {
    if (!doc) return;
    let active = true,
      url = "";
    void centralService
      .original(doc.batch_id, doc.job_id)
      .then(async (blob) => {
        if (!active) return;
        url = URL.createObjectURL(blob);
        setOriginal(url);
        if (/\.(csv|ofx)$/i.test(doc.filename)) {
          const text = await blob.text();
          if (active) setOriginalText(text);
        }
      })
      .catch(() => {
        if (active)
          setOriginalError(
            "O original não está disponível agora. Atualize a consulta para tentar novamente.",
          );
      });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc]);
  const accepted =
    doc?.state === "accepted" || doc?.state === "legacy_accepted";
  const dirty =
    !!doc &&
    rows.some(
      (r, i) =>
        r.date !== doc.movements[i].date ||
        r.amount !== doc.movements[i].amount ||
        r.description !== doc.movements[i].description,
    );
  const identityDirty =
    !!doc &&
    (client !== (doc.client_id ?? "") ||
      doc.movements.some(
        (r) => (mapping[r.id] ?? "") !== (r.account_id ?? ""),
      ));
  useEffect(() => {
    onDirtyChange?.(dirty || identityDirty);
    const leaving = (event: BeforeUnloadEvent) => {
      if (dirty || identityDirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", leaving);
    return () => {
      window.removeEventListener("beforeunload", leaving);
      onDirtyChange?.(false);
    };
  }, [dirty, identityDirty, onDirtyChange]);
  async function run(action: () => Promise<unknown>, reload = true) {
    setBusy(true);
    setError("");
    try {
      await action();
      if (reload) {
        // Keep inputs locked until the committed version has been read back.
        // Otherwise a late refresh can replace a new user edit with old rows.
        const committed = await request<Document>(
          `/api/pro/document-work/${encodeURIComponent(id)}`,
        );
        setDoc(committed);
        setRows(committed.movements);
        setClient(committed.client_id ?? "");
        setMapping(
          Object.fromEntries(
            committed.movements.map((r) => [r.id, r.account_id ?? ""]),
          ),
        );
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível salvar.");
    } finally {
      setBusy(false);
    }
  }
  async function save(reviewed = false) {
    if (!doc) return;
    const edits = reviewed
      ? []
      : rows
          .filter(
            (r, i) =>
              r.date !== doc.movements[i].date ||
              r.amount !== doc.movements[i].amount ||
              r.description !== doc.movements[i].description,
          )
          .map((r) => {
            if (!/^-?\d+(\.\d{1,2})?$/.test(r.amount))
              throw new Error("Informe um valor com até duas casas decimais.");
            const amount = Number(r.amount);
            return {
              movement_id: r.id,
              action: "update",
              date: r.date,
              description: r.description,
              credit: amount >= 0 ? amount : 0,
              debit: amount < 0 ? -amount : 0,
            };
          });
    await request(`/api/pro/document-work/${id}`, {
      expected_version: doc.version,
      operation_id: crypto.randomUUID(),
      editing_context: accepted ? "financial" : "preparation",
      reason,
      edits,
      reviewed,
    });
    setConfirm(false);
  }
  const groups = new Map<string, Document["movements"]>();
  for (const row of doc?.movements ?? []) {
    const source = row.source.statement_account;
    const key = source
      ? `Agência ${source.bank_branch || "não informada"} · Conta ${source.account_number || "não informada"}`
      : "Conta não identificada no arquivo";
    groups.set(key, [...(groups.get(key) ?? []), row]);
  }
  if (!doc)
    return (
      <>
        <button className="button" onClick={close}>
          Voltar
        </button>
        <p role={error ? "alert" : "status"}>
          {error || "Carregando documento…"}
        </p>
      </>
    );
  return (
    <>
      <div className="w-page-heading">
        <div>
          <button className="button" disabled={busy} onClick={close}>
            ← Voltar à consulta
          </button>
          <h1>{doc.filename}</h1>
          <p>
            {accepted
              ? "Revise a origem e confirme a correção para atualizar o Financeiro."
              : "Identifique, confira e escolha onde utilizar os dados."}
          </p>
        </div>
      </div>
      {error && (
        <p role="alert" className="e3-notice">
          {error}
        </p>
      )}
      <div className="e3-filters">
        <button
          className="button"
          disabled={busy}
          onClick={() => {
            if (
              (!dirty && !identityDirty) ||
              window.confirm("Descartar o rascunho e carregar a versão salva?")
            )
              void run(() => Promise.resolve());
          }}
        >
          Atualizar consulta
        </button>
        <button className="button" onClick={() => setMobileOriginal((v) => !v)}>
          {mobileOriginal ? "Mostrar dados" : "Mostrar original"}
        </button>
        <label>
          Exportar como
          <select
            aria-label="Exportar como"
            value=""
            disabled={busy || dirty || identityDirty}
            onChange={(e) => {
              const format = e.target.value;
              if (format)
                void run(
                  () =>
                    download(
                      `/convert-report/${id}?format=${format}&expected_version=${doc.version}`,
                      doc.filename.replace(/\.[^.]+$/, "") + "." + format,
                    ),
                  false,
                );
            }}
          >
            <option value="">Selecione o formato</option>
            <option value="ofx">OFX</option>
            <option value="csv">CSV</option>
            <option value="xlsx">Excel</option>
          </select>
        </label>
        {original && (
          <a className="button" href={original} download={doc.filename}>
            Baixar original
          </a>
        )}
      </div>
      <div className="e3-review">
        <section className={!mobileOriginal ? "e3-hide-mobile" : ""}>
          {originalError ? (
            <p role="alert">{originalError}</p>
          ) : originalText ? (
            <pre className="e3-original">{originalText}</pre>
          ) : original && /\.pdf$/i.test(doc.filename) ? (
            <iframe
              title="Documento original"
              className="e3-original"
              src={original}
            />
          ) : (
            <p>Use “Baixar original” para abrir o arquivo no seu computador.</p>
          )}
        </section>
        <section className={mobileOriginal ? "e3-hide-mobile" : ""}>
          <div className="e3-card">
            <h2>Identificação</h2>
            <label>
              Cliente
              <select
                aria-label="Cliente"
                value={client}
                disabled={busy || accepted || dirty}
                onChange={(e) => {
                  setClient(e.target.value);
                  setMapping({});
                }}
              >
                <option value="">Selecione o cliente</option>
                {catalog.clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            {!accepted && (
              <button
                className="button"
                disabled={busy || dirty}
                onClick={() =>
                  void run(async () => {
                    const name = window.prompt("Nome do cliente");
                    if (!name?.trim()) return;
                    const c = await organization.saveClient({
                      name: name.trim(),
                      trade_name: "",
                      tax_id: null,
                    });
                    onCatalog();
                    setClient(c.id);
                  }, false)
                }
              >
                Cadastrar cliente
              </button>
            )}
            {[...groups].map(([key, members]) => (
              <label key={key}>
                {key}
                <select
                  aria-label={key}
                  disabled={busy || accepted || dirty}
                  value={
                    members.every(
                      (r) => mapping[r.id] === mapping[members[0].id],
                    )
                      ? (mapping[members[0].id] ?? "")
                      : ""
                  }
                  onChange={(e) =>
                    setMapping((old) => ({
                      ...old,
                      ...Object.fromEntries(
                        members.map((r) => [r.id, e.target.value]),
                      ),
                    }))
                  }
                >
                  <option value="">Selecione a conta</option>
                  {catalog.accounts
                    .filter((a) => a.client_id === client)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name} · {a.account_number}
                      </option>
                    ))}
                </select>
              </label>
            ))}
            {!accepted && (
              <div className="e3-filters">
                <button
                  className="button"
                  disabled={busy || !client || dirty}
                  onClick={() =>
                    void run(async () => {
                      const name = window.prompt("Nome da conta");
                      if (!name?.trim()) return;
                      const number = window.prompt("Número da conta");
                      if (!number?.trim()) return;
                      await organization.saveAccount({
                        client_id: client,
                        name: name.trim(),
                        account_number: number.trim(),
                        bank_code: "",
                        branch: "",
                      });
                      onCatalog();
                    }, false)
                  }
                >
                  Cadastrar conta
                </button>
                <button
                  className="button"
                  disabled={
                    busy ||
                    dirty ||
                    !client ||
                    !rows.length ||
                    rows.some((r) => !mapping[r.id])
                  }
                  onClick={() =>
                    void run(() =>
                      centralService.identify(id, {
                        client_id: client,
                        accounts: mapping,
                        expected_version: doc.version,
                        expected_context_version: doc.context_version ?? 0,
                        operation_id: crypto.randomUUID(),
                      }),
                    )
                  }
                >
                  Salvar identificação
                </button>
              </div>
            )}
          </div>
          {identityDirty && (
            <p className="e3-notice">
              Salve a identificação para continuar a conferência.
            </p>
          )}
          {doc.blockers
            .filter((b) => b !== "already_accepted")
            .map((b) => (
              <p className="e3-notice" key={b}>
                {importBlockers[b] ??
                  "Confira os dados extraídos antes de continuar."}
              </p>
            ))}
          {doc.warnings.length > 0 && (
            <p className="e3-notice">
              A extração indicou pontos para revisão. Compare datas, valores e
              contas com o original antes de confirmar.
            </p>
          )}
          <p>
            Saldo inicial informado: {doc.opening_balance ?? "Não identificado"}{" "}
            · Saldo final informado: {doc.closing_balance ?? "Não identificado"}
          </p>
          <div className="e3-table">
            <table>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Descrição</th>
                  <th>Valor</th>
                  <th>Origem</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={r.id}>
                    <td>
                      <input
                        aria-label={`Data ${i + 1}`}
                        type="date"
                        value={r.date}
                        disabled={busy || identityDirty}
                        onChange={(e) =>
                          setRows((old) =>
                            old.map((x) =>
                              x.id === r.id
                                ? { ...x, date: e.target.value }
                                : x,
                            ),
                          )
                        }
                      />
                    </td>
                    <td>
                      <input
                        aria-label={`Descrição ${i + 1}`}
                        value={r.description ?? ""}
                        disabled={busy || identityDirty}
                        onChange={(e) =>
                          setRows((old) =>
                            old.map((x) =>
                              x.id === r.id
                                ? { ...x, description: e.target.value }
                                : x,
                            ),
                          )
                        }
                      />
                    </td>
                    <td>
                      <input
                        aria-label={`Valor ${i + 1}`}
                        inputMode="decimal"
                        value={r.amount}
                        disabled={busy || identityDirty}
                        onChange={(e) =>
                          setRows((old) =>
                            old.map((x) =>
                              x.id === r.id
                                ? {
                                    ...x,
                                    amount: e.target.value.replace(",", "."),
                                  }
                                : x,
                            ),
                          )
                        }
                      />
                    </td>
                    <td>
                      {r.source.source_page
                        ? `Página ${r.source.source_page}`
                        : "Original"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="e3-filters">
            <button
              className="button primary"
              disabled={busy || !dirty || identityDirty}
              onClick={() =>
                accepted ? setConfirm(true) : void run(() => save())
              }
            >
              {accepted
                ? "Confirmar correção no Financeiro"
                : "Salvar alterações"}
            </button>
            {!accepted && (
              <>
                <button
                  className="button"
                  disabled={
                    busy ||
                    dirty ||
                    identityDirty ||
                    !doc.client_id ||
                    doc.movements.some((r) => !r.account_id)
                  }
                  onClick={() => void run(() => save(true))}
                >
                  Concluir conferência
                </button>
                <button
                  className="button"
                  disabled={
                    busy || dirty || identityDirty || doc.blockers.length > 0
                  }
                  onClick={() => sent(id)}
                >
                  Enviar para…
                </button>
              </>
            )}
          </div>
          {confirm && (
            <div
              className="e3-card"
              role="region"
              aria-label="Confirmar correção"
            >
              <h2>Atualizar o Financeiro</h2>
              <p>
                Esta correção altera os movimentos utilizados nas consultas. O
                arquivo original será preservado.
              </p>
              <label>
                Motivo da correção
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <button className="button" onClick={() => setConfirm(false)}>
                Cancelar
              </button>
              <button
                className="button primary"
                disabled={busy || !reason.trim()}
                onClick={() => void run(() => save())}
              >
                Confirmar atualização
              </button>
            </div>
          )}
          <details className="e3-card">
            <summary>Histórico</summary>
            {doc.history.map((h) => (
              <div key={h.operation_id}>
                <p>
                  Versão {h.version}
                  {h.metadata_change.reason
                    ? ` · ${h.metadata_change.reason}`
                    : " · Conferência ou identificação registrada"}
                </p>
                <small>
                  {h.created_at
                    ? new Date(h.created_at).toLocaleString("pt-BR")
                    : ""}
                </small>
                {h.changes
                  ?.filter((c) => c.before_value?.row && c.after_value.row)
                  .map((c, i) => (
                    <p key={i}>
                      Antes: {c.before_value?.row?.date} ·{" "}
                      {c.before_value?.row?.description} ·{" "}
                      {c.before_value?.row?.amount}
                      <br />
                      Depois: {c.after_value.row?.date} ·{" "}
                      {c.after_value.row?.description} ·{" "}
                      {c.after_value.row?.amount}
                    </p>
                  ))}
              </div>
            ))}
          </details>
        </section>
      </div>
    </>
  );
}
