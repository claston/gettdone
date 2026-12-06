import { Upload } from "lucide-react";
import { Modal } from "./modal";

export function ImportDocuments({
  files,
  setFiles,
  busy,
  error,
  close,
  submit,
}: {
  files: File[];
  setFiles(files: File[]): void;
  busy: boolean;
  error: string;
  close(): void;
  submit(): void;
}) {
  return (
    <Modal title="Importar documentos" close={close} busy={busy}>
      <p>
        Receba os documentos aqui. A identificação e a conferência acontecem
        antes de qualquer envio ao Financeiro.
      </p>
      <div className="w-upload">
        <Upload size={26} />
        <strong>Escolher arquivos do computador</strong>
        <span>Até 12 extratos em PDF, OFX, CSV ou Excel (XLSX)</span>
        <input
          aria-label="Arquivos para importar"
          type="file"
          multiple
          accept=".pdf,.ofx,.csv,.xlsx"
          disabled={busy}
          onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
        />
      </div>
      {files.length > 0 && (
        <ul className="e3-selected-files">
          {files.map((file, i) => (
            <li key={`${file.name}-${i}`}>{file.name}</li>
          ))}
        </ul>
      )}
      {(error || files.length > 12) && (
        <p className="w-error" role="alert">
          {error || "Selecione até 12 arquivos por importação."}
        </p>
      )}
      {busy && <p role="status">Enviando arquivos…</p>}
      <div className="w-dialog-actions">
        <button className="button" disabled={busy} onClick={close}>
          Voltar aos documentos
        </button>
        <button
          className="button primary"
          disabled={busy || files.length < 1 || files.length > 12}
          onClick={submit}
        >
          {busy ? "Enviando…" : "Importar"}
        </button>
      </div>
    </Modal>
  );
}
