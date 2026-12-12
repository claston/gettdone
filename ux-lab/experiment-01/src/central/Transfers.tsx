import { useState } from "react";
import {
  AlertCircle,
  Check,
  Download,
  FileArchive,
  FileSpreadsheet,
  FileText,
} from "lucide-react";
import { Modal } from "../Modal";
import { centralExport, download, exportSelection } from "./files";
import { importChoices, importExamples, type CentralState } from "./model";

export function ReceiveDialog({
  state,
  done,
  close,
}: {
  state: CentralState;
  done: (s: CentralState) => void;
  close: () => void;
}) {
  const [selected, setSelected] = useState(["late-invoice", "receipt-pdf"]);
  return (
    <Modal
      title="Adicionar informações"
      onClose={close}
      className="d-modal d-receive-modal"
    >
      <p className="d-dialog-intro">
        Escolha arquivos fictícios para simular o recebimento. As informações
        conhecidas serão preservadas.
      </p>
      <div className="d-import-choices">
        {importChoices.map((c) => (
          <label
            key={c.id}
            className={selected.includes(c.id) ? "selected" : ""}
          >
            <input
              type="checkbox"
              aria-label={`Importar ${c.name}`}
              checked={selected.includes(c.id)}
              onChange={() =>
                setSelected((ids) =>
                  ids.includes(c.id)
                    ? ids.filter((id) => id !== c.id)
                    : [...ids, c.id],
                )
              }
            />
            <span className="d-format-mark">{c.format}</span>
            <span>
              <strong>{c.name}</strong>
              <small>{c.file}</small>
            </span>
          </label>
        ))}
      </div>
      <div className="d-demo-note">
        Simulação local com arquivos representativos de PDF, OFX, XML, CSV e
        Excel. Não há extração nem correlação real.
      </div>
      <footer className="modal-footer">
        <button className="button secondary-button" onClick={close}>
          Cancelar
        </button>
        <button
          className="button primary"
          disabled={!selected.length}
          onClick={() => done(importExamples(state, selected).state)}
        >
          Importar {selected.length}{" "}
          {selected.length === 1 ? "exemplo" : "exemplos"}
        </button>
      </footer>
    </Modal>
  );
}

export function ReuseDialog({
  state,
  ids,
  close,
  review,
}: {
  state: CentralState;
  ids: string[];
  close: () => void;
  review: (ids: string[]) => void;
}) {
  const [format, setFormat] = useState<"xlsx" | "ofx" | "zip">("xlsx");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const selection = exportSelection(state, ids);
  const included =
    format === "ofx"
      ? selection.movements.length
      : selection.movements.length + selection.documents.length;
  return (
    <Modal
      title="Reutilizar informações"
      onClose={close}
      className="d-modal d-reuse-modal"
    >
      <p className="d-dialog-intro">
        Leve os dados revisados com suas referências de origem. Relações
        sugeridas ou rejeitadas não serão apresentadas como confirmadas.
      </p>
      <fieldset className="d-export-formats">
        <legend className="visually-hidden">Formato</legend>
        {[
          {
            id: "xlsx",
            label: "Excel",
            help: "Movimentações, documentos e relações confirmadas em abas separadas.",
            icon: FileSpreadsheet,
          },
          {
            id: "ofx",
            label: "OFX",
            help: "Somente movimentações revisadas; um arquivo por conta.",
            icon: FileText,
          },
          {
            id: "zip",
            label: "ZIP",
            help: "Originais integrais dos itens e de suas relações confirmadas.",
            icon: FileArchive,
          },
        ].map((f) => (
          <label key={f.id} className={format === f.id ? "selected" : ""}>
            <input
              type="radio"
              name="central-format"
              aria-label={`Formato ${f.label}`}
              checked={format === f.id}
              onChange={() => {
                setFormat(f.id as typeof format);
                setMessage("");
              }}
            />
            <f.icon size={22} />
            <span>
              <strong>{f.label}</strong>
              <small>{f.help}</small>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="d-export-inventory">
        <strong>
          {included}{" "}
          {included === 1
            ? "informação revisada selecionada"
            : "informações revisadas selecionadas"}
        </strong>
        {selection.movements.length > 0 && (
          <span>
            {selection.movements.length}{" "}
            {selection.movements.length === 1
              ? "movimentação bancária"
              : "movimentações bancárias"}
          </span>
        )}
        {format !== "ofx" && selection.documents.length > 0 && (
          <span>
            {selection.documents.length}{" "}
            {selection.documents.length === 1
              ? "documento financeiro ou fiscal"
              : "documentos financeiros e fiscais"}
          </span>
        )}
        {format !== "ofx" && selection.relations.length > 0 && (
          <span>
            {selection.relations.length}{" "}
            {selection.relations.length === 1
              ? "relação confirmada"
              : "relações confirmadas"}
          </span>
        )}
      </div>
      {selection.excluded.length > 0 && (
        <div className="d-warning">
          <AlertCircle size={18} />
          <div>
            <strong>
              {selection.excluded.length}{" "}
              {selection.excluded.length === 1
                ? "informação ficará de fora"
                : "informações ficarão de fora"}
            </strong>
            <p>
              Há campos não revisados, identificação incompleta ou documentos
              marcados como cópia.
            </p>
            <button
              className="d-text-link"
              onClick={() => review(selection.excluded)}
            >
              Ver informações excluídas
            </button>
          </div>
        </div>
      )}
      {format === "ofx" && selection.documents.length > 0 && (
        <p className="d-format-note">
          Notas, comprovantes e relatórios não entram no OFX. Escolha Excel para
          levar essas informações.
        </p>
      )}
      <p className="d-format-note">
        {format === "ofx"
          ? "Não são criados lançamentos para taxas ou valores ainda não relacionados. Este arquivo demonstrativo contém movimentos selecionados, sem declarar saldo global ou conciliação."
          : format === "zip"
            ? "Cada arquivo original é incluído integralmente e pode conter outros lançamentos além da seleção."
            : "Pagamentos e notas permanecem separados. Valores de comprovantes não são somados novamente aos movimentos."}
      </p>
      <p className="d-format-note">
        Os documentos disponíveis não comprovam que todo o período foi recebido.
      </p>
      {message && (
        <div className="d-feedback" role="status">
          <Check size={17} />
          {message}
        </div>
      )}
      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}
      <footer className="modal-footer">
        <button className="button secondary-button" onClick={close}>
          Voltar
        </button>
        <button
          className="button primary"
          disabled={!included || busy}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              const result = await centralExport(state, ids, format);
              download(result.blob, result.name);
              setMessage("Download preparado com informações de demonstração.");
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <Download size={16} />
          {busy ? "Preparando…" : "Baixar informações"}
        </button>
      </footer>
    </Modal>
  );
}
