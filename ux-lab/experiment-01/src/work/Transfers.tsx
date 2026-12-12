import { useState } from "react";
import { Upload, Check, Landmark, FileText } from "lucide-react";
import { Modal } from "../Modal";
import {
  companies,
  companyName,
  accountLabel,
  statements,
  money,
  contextFor,
  emptyFilter,
} from "../finance/model";
import {
  importExamples,
  importFiles,
  initialExamples,
  sendBlocker,
  sendDocuments,
  type WorkState,
} from "./model";

export function ImportDialog({
  state,
  change,
  close,
}: {
  state: WorkState;
  change: (s: WorkState) => void;
  close: () => void;
}) {
  const [ids, setIds] = useState(
    initialExamples
      .filter((d) => !state.docs.some((x) => x.fingerprint === d.fingerprint))
      .map((d) => d.id),
  );
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [result, setResult] = useState("");
  return (
    <Modal title="Importar documentos" onClose={busy ? () => {} : close}>
      <div className="w-dialog-body">
        <p>
          Receba os documentos aqui. A identificação e a conferência acontecem
          antes de qualquer envio ao Financeiro.
        </p>
        <div className="w-upload">
          <Upload size={26} />
          <strong>Escolher arquivos do computador</strong>
          <span>
            PDF, OFX, CSV, Excel, XML, texto ou imagem · até 1 MB por arquivo
          </span>
          <input
            aria-label="Escolher arquivos"
            type="file"
            multiple
            accept=".pdf,.ofx,.csv,.xlsx,.xml,.txt,.png,.jpg,.jpeg"
            disabled={busy}
            onChange={async (e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = "";
              if (!files.length) return;
              setBusy(true);
              setError("");
              try {
                const value = await importFiles(state, files);
                change({
                  ...value.state,
                  tab: "pending",
                  search: "",
                  company: "",
                  kind: "",
                  month: "",
                });
                setResult(
                  [
                    value.added
                      ? `${value.added} ${value.added === 1 ? "arquivo recebido" : "arquivos recebidos"}.`
                      : "",
                    value.duplicates
                      ? `${value.duplicates} ${value.duplicates === 1 ? "arquivo já estava na central e não foi duplicado" : "arquivos já estavam na central e não foram duplicados"}.`
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" "),
                );
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          />
        </div>
        <p className="w-notice">
          Arquivos reais ficam neste navegador, sem extração automática. Use os
          exemplos abaixo para experimentar dados extraídos, conferência e
          envio.
        </p>
        <h3>Exemplos para experimentar</h3>
        <div className="w-example-list">
          {initialExamples
            .filter((d) => !d.id.startsWith("aurora-oct"))
            .map((d) => {
              const exists = state.docs.some(
                (x) => x.fingerprint === d.fingerprint,
              );
              return (
                <label key={d.id}>
                  <input
                    type="checkbox"
                    checked={ids.includes(d.id)}
                    disabled={exists || busy}
                    onChange={() =>
                      setIds(
                        ids.includes(d.id)
                          ? ids.filter((x) => x !== d.id)
                          : [...ids, d.id],
                      )
                    }
                  />
                  <span>
                    <strong>{d.name}</strong>
                    <small>
                      {exists
                        ? "Já recebido"
                        : companyName(d.companyId) || "Cliente a identificar"}
                    </small>
                  </span>
                  {exists && <Check size={16} />}
                </label>
              );
            })}
        </div>
        {error && (
          <p role="alert" className="w-error">
            {error}
          </p>
        )}
        {result && (
          <p role="status" className="w-notice">
            {result}
          </p>
        )}
        <div className="w-dialog-actions">
          <button className="button" disabled={busy} onClick={close}>
            Voltar aos documentos
          </button>
          <button
            className="button primary"
            disabled={busy || !ids.length}
            onClick={() => {
              change({
                ...importExamples(state, ids),
                tab: "pending",
                search: "",
                company: "",
                kind: "",
                month: "",
              });
              close();
            }}
          >
            Importar exemplos selecionados
          </button>
        </div>
      </div>
    </Modal>
  );
}

export function SendDialog({
  state: s,
  ids: initialIds,
  change,
  close,
}: {
  state: WorkState;
  ids: string[];
  change: (s: WorkState) => void;
  close: () => void;
}) {
  const [ids, setIds] = useState(initialIds),
    [error, setError] = useState(""),
    [done, setDone] = useState(false);
  const all = initialIds
    .map((id) => s.docs.find((d) => d.id === id)!)
    .filter(Boolean);
  const docs = all.filter((d) => ids.includes(d.id));
  const blocked = !docs.length || docs.some((d) => sendBlocker(s, d));
  const first = docs[0];
  const viewFinancial = () => {
    change({
      ...s,
      area: "finance",
      financeView: "movements",
      context: contextFor(first.companyId, first.month),
      table: emptyFilter(),
      review: null,
    });
    close();
  };
  return (
    <Modal
      title={done ? "Documentos enviados" : "Enviar dados para…"}
      onClose={close}
    >
      <div className="w-dialog-body">
        {done ? (
          <>
            <div className="w-success">
              <Check size={30} />
              <h3>Os movimentos estão no Financeiro</h3>
            </div>
            <p>
              {docs.length} {docs.length === 1 ? "extrato" : "extratos"}, com{" "}
              {docs.reduce((n, d) => n + d.rows.length, 0)}{" "}
              {docs.reduce((n, d) => n + d.rows.length, 0) === 1
                ? "movimento"
                : "movimentos"}
              . Os documentos continuam na central, com seus originais e
              histórico.
            </p>
            <div className="w-dialog-actions">
              <button className="button" onClick={close}>
                Continuar nos documentos
              </button>
              <button className="button primary" onClick={viewFinancial}>
                Ver no Financeiro
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="w-destinations">
              <div className="selected">
                <Landmark size={22} />
                <strong>Central Financeira</strong>
                <span>Movimentos bancários conferidos</span>
                <Check size={17} />
              </div>
              <div>
                <FileText size={21} />
                <strong>Contábil e Fiscal</strong>
                <span>Destinos futuros · fora deste experimento</span>
              </div>
            </div>
            <p>
              Confira a seleção. Todos os movimentos de cada extrato selecionado
              serão enviados, sem recorte pelo filtro da lista.
            </p>
            {all.map((d) => {
              const blocker = sendBlocker(s, d),
                source = statements.find((x) => x.id === d.sourceId);
              return (
                <label
                  className={`w-send-item ${blocker ? "blocked" : ""}`}
                  key={d.id}
                >
                  <input
                    type="checkbox"
                    checked={ids.includes(d.id)}
                    onChange={() =>
                      setIds(
                        ids.includes(d.id)
                          ? ids.filter((x) => x !== d.id)
                          : [...ids, d.id],
                      )
                    }
                  />
                  <div>
                    <strong>{d.name}</strong>
                    <span>
                      {companyName(d.companyId) || "Cliente a identificar"}
                      {d.accountId ? ` · ${accountLabel(d.accountId)}` : ""}
                    </span>
                    {blocker ? (
                      <p>{blocker}. Desmarque para enviar os demais.</p>
                    ) : (
                      <>
                        <small>
                          {d.rows.length} movimentos · {source?.from} a{" "}
                          {source?.to} · versão {d.version}
                        </small>
                        <small>
                          Saldo inicial {money(source!.opening)} · final{" "}
                          {money(source!.closing)}
                        </small>
                      </>
                    )}
                  </div>
                </label>
              );
            })}
            <p className="w-notice subtle">
              O envio não comprova que o período da empresa está completo. Notas
              e comprovantes permanecem como documentos; não criam outra
              movimentação bancária.
            </p>
            {docs.some((d) => d.companyId !== first?.companyId) && (
              <p>
                Esta seleção contém documentos de{" "}
                {
                  companies.filter((c) =>
                    docs.some((d) => d.companyId === c.id),
                  ).length
                }{" "}
                clientes. Cada extrato irá para a empresa identificada acima.
              </p>
            )}
            {error && (
              <p role="alert" className="w-error">
                {error}
              </p>
            )}
            <div className="w-dialog-actions">
              <button className="button" onClick={close}>
                Cancelar
              </button>
              <button
                className="button primary"
                disabled={Boolean(blocked)}
                onClick={() => {
                  try {
                    change(sendDocuments(s, ids));
                    setDone(true);
                  } catch (e) {
                    setError((e as Error).message);
                  }
                }}
              >
                Confirmar envio ao Financeiro
              </button>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
