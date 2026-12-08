import { LoaderCircle, Upload } from "lucide-react";
import { useRef } from "react";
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
  const picker = useRef<HTMLInputElement>(null);
  return (
    <Modal title="Importar documentos" close={close} busy={busy}>
      {busy && (
        <p role="status" className="e3-import-progress">
          <LoaderCircle size={18} aria-hidden="true" />
          Enviando arquivos…
        </p>
      )}
      <p>
        Receba os documentos aqui. A identificação e a conferência acontecem
        antes de qualquer envio ao Financeiro.
      </p>
      <div className="w-upload">
        <Upload size={26} />
        <strong>Escolher arquivos do computador</strong>
        <span>Até 12 extratos em PDF, OFX, CSV ou Excel (XLSX)</span>
        <button
          className="button"
          type="button"
          disabled={busy}
          onClick={() => picker.current?.click()}
        >
          <Upload size={16} />
          Escolher arquivos
        </button>
        <input
          ref={picker}
          hidden
          aria-label="Arquivos para importar"
          type="file"
          multiple
          accept=".pdf,.ofx,.csv,.xlsx"
          disabled={busy}
          onChange={(e) => {
            setFiles(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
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
