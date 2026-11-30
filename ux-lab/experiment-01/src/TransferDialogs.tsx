import { useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  Download,
  FileArchive,
  FileSpreadsheet,
  FileText,
  Upload,
} from "lucide-react";
import { Modal } from "./Modal";
import {
  canConfirm,
  clientName,
  demoUploads,
  inferFile,
  kindNames,
  needsIdentity,
  prepareExport,
  type Document,
  type Format,
} from "./data";
import { exportFiles } from "./files";

export function UploadDialog({
  add,
  identify,
  close,
  availableStorage,
}: {
  add: (docs: Document[]) => void;
  identify: (id: string, queue: string[]) => void;
  close: () => void;
  availableStorage: number;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [added, setAdded] = useState<Document[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const missing = added.filter(needsIdentity);
  const addDemo = () => {
    const docs = demoUploads();
    add(docs);
    setAdded(docs);
  };
  const upload = async (files: FileList | File[]) => {
    setBusy(true);
    const accepted: Document[] = [];
    const rejected: string[] = [];
    let size = 0;
    for (const file of Array.from(files)) {
      if (!/\.pdf$/i.test(file.name)) {
        rejected.push(`${file.name}: escolha um PDF.`);
        continue;
      }
      if (
        file.size > 1024 * 1024 ||
        size + file.size * 1.4 > availableStorage
      ) {
        rejected.push(
          `${file.name}: o espaço deste experimento é limitado. Use um PDF de até 1 MB ou os exemplos.`,
        );
        continue;
      }
      const header = await file.slice(0, 5).text();
      if (header !== "%PDF-") {
        rejected.push(`${file.name}: o conteúdo não é um PDF válido.`);
        continue;
      }
      const originalData = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      const inferred = inferFile(file.name);
      size += originalData.length;
      accepted.push({
        id: crypto.randomUUID(),
        name: file.name,
        ...inferred,
        originalClientId: inferred.clientId,
        originalMonth: inferred.month,
        originalKind: inferred.kind,
        originalData,
        uploaded: true,
        transactions: [],
        originalTransactions: [],
        opening: 0,
        closing: 0,
        total: 0,
        supplier: "",
        account: "",
        bank: "",
        reviewed: false,
        exported: false,
        note: "",
      });
    }
    if (accepted.length) {
      add(accepted);
      setAdded(accepted);
    }
    setErrors(rejected);
    setBusy(false);
  };
  return (
    <Modal title="Enviar documentos" onClose={close} className="upload-modal">
      {!added.length ? (
        <>
          <p className="modal-intro">
            Envie os arquivos juntos. Depois, confira apenas o que precisa de
            atenção.
          </p>
          <div
            className={`dropzone ${dragging ? "dragging" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              void upload(e.dataTransfer.files).catch(() => {
                setErrors([
                  "Não foi possível ler o arquivo. Tente um dos exemplos.",
                ]);
                setBusy(false);
              });
            }}
          >
            <Upload size={28} />
            <strong>Arraste seus PDFs até aqui</strong>
            <span>Vários arquivos de uma vez · até 1 MB por PDF</span>
            <button
              className="button primary"
              disabled={busy}
              onClick={() => input.current?.click()}
            >
              {busy ? "Lendo documentos…" : "Escolher arquivos"}
            </button>
            <input
              ref={input}
              className="visually-hidden"
              type="file"
              multiple
              accept="application/pdf,.pdf"
              aria-label="Escolher PDFs"
              onChange={(e) => {
                if (e.target.files)
                  void upload(e.target.files).catch(() => {
                    setErrors([
                      "Não foi possível ler o arquivo. Tente um dos exemplos.",
                    ]);
                    setBusy(false);
                  });
              }}
            />
          </div>
          <div className="demo-upload">
            <div>
              <strong>Quer experimentar sem separar arquivos?</strong>
              <p>
                Um extrato, uma nota e um comprovante fictícios. Um deles
                precisará de identificação.
              </p>
            </div>
            <button
              className="button secondary-button"
              onClick={addDemo}
              disabled={busy}
            >
              Usar 3 documentos de exemplo
            </button>
          </div>
          <p className="field-help">
            Laboratório local. Use documentos fictícios. A identificação de
            arquivos enviados considera o nome do cliente, o tipo e o mês
            presentes no nome do arquivo.
          </p>
        </>
      ) : (
        <>
          <div className="upload-success">
            <span className="success-icon">
              <Check size={24} />
            </span>
            <h3>
              {added.length}{" "}
              {added.length === 1
                ? "documento adicionado"
                : "documentos adicionados"}
            </h3>
            <p>
              {missing.length
                ? `${missing.length} ${missing.length === 1 ? "documento precisa" : "documentos precisam"} de identificação.`
                : "Os documentos estão prontos para conferência."}
            </p>
          </div>
          <div className="uploaded-list">
            {added.map((d) => (
              <div key={d.id}>
                <FileText size={19} />
                <span>
                  <strong>{d.name}</strong>
                  <small>
                    {needsIdentity(d)
                      ? "Complete a identificação"
                      : `${clientName(d.clientId)} · ${kindNames[d.kind]}`}
                  </small>
                </span>
                {needsIdentity(d) ? (
                  <AlertCircle size={17} className="amber-text" />
                ) : (
                  <Check size={17} className="green-text" />
                )}
              </div>
            ))}
          </div>
          <div className="modal-footer">
            <button className="button secondary-button" onClick={close}>
              Voltar ao trabalho
            </button>
            <button
              className="button primary"
              onClick={() => {
                const queue = (missing.length ? missing : added).map(
                  (d) => d.id,
                );
                identify(queue[0], queue);
              }}
            >
              {missing.length ? "Identificar documento" : "Conferir documentos"}
            </button>
          </div>
        </>
      )}
      {!!errors.length && (
        <div className="notice warning" role="alert">
          <div>
            <strong>Alguns arquivos não foram adicionados</strong>
            {errors.map((error) => (
              <p key={error}>{error}</p>
            ))}
          </div>
        </div>
      )}
    </Modal>
  );
}

export function ExportDialog({
  docs,
  close,
  exported,
  review,
}: {
  docs: Document[];
  close: () => void;
  exported: (ids: string[]) => void;
  review: (id: string, queue: string[]) => void;
}) {
  const [format, setFormat] = useState<Format>("zip");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const { included, excluded } = prepareExport(docs, format);
  const pending = docs.filter((d) => !d.reviewed || !canConfirm(d));
  const choices: {
    format: Format;
    title: string;
    description: string;
    icon: typeof FileText;
  }[] = [
    {
      format: "ofx",
      title: "OFX",
      description: "Lançamentos bancários · um arquivo por extrato",
      icon: FileText,
    },
    {
      format: "excel",
      title: "Excel",
      description: "Lista de documentos e lançamentos em abas separadas",
      icon: FileSpreadsheet,
    },
    {
      format: "zip",
      title: "ZIP",
      description: "PDFs originais organizados por cliente e mês",
      icon: FileArchive,
    },
  ];
  return (
    <Modal title="Preparar exportação" onClose={close} className="export-modal">
      <p className="modal-intro">
        {docs.length}{" "}
        {docs.length === 1
          ? "documento selecionado"
          : "documentos selecionados"}
        . Escolha o que deseja levar para a contabilidade.
      </p>
      <fieldset className="format-choices">
        <legend className="visually-hidden">Formato de exportação</legend>
        {choices.map(({ format: f, title, description, icon: Icon }) => (
          <label key={f} className={format === f ? "selected" : ""}>
            <input
              type="radio"
              name="format"
              value={f}
              checked={format === f}
              onChange={() => {
                setFormat(f);
                setDone(false);
              }}
              aria-label={`${title} · ${description}`}
            />
            <Icon size={22} />
            <span>
              <strong>{title}</strong>
              <small>{description}</small>
            </span>
          </label>
        ))}
      </fieldset>
      <div className="export-summary">
        <strong>
          {included.length}{" "}
          {included.length === 1
            ? "documento será incluído"
            : "documentos serão incluídos"}
        </strong>
        <span>
          {format === "ofx" && included.length > 1
            ? "Os arquivos OFX serão baixados juntos em um ZIP."
            : format === "excel"
              ? "Uma planilha .xlsx com os dados conferidos."
              : format === "zip"
                ? "Os originais permanecem como foram recebidos."
                : "Um arquivo .ofx com os lançamentos conferidos."}
        </span>
      </div>
      {!!excluded.length && (
        <div className="notice warning">
          <AlertCircle size={19} />
          <div>
            <strong>
              {excluded.length}{" "}
              {excluded.length === 1
                ? "documento ficará de fora"
                : "documentos ficarão de fora"}
            </strong>
            <p>
              {pending.length
                ? `${pending.length} ${pending.length === 1 ? "ainda precisa" : "ainda precisam"} de conferência.`
                : "OFX inclui somente extratos bancários."}
              {format === "ofx" &&
              pending.length > 0 &&
              excluded.length > pending.length
                ? " Outros tipos de documento também não entram no OFX."
                : ""}
            </p>
            <details>
              <summary>Ver documentos excluídos</summary>
              <ul>
                {excluded.map((d) => (
                  <li key={d.id}>
                    {d.name} ·{" "}
                    {!d.reviewed || !canConfirm(d)
                      ? "conferência pendente"
                      : "não é extrato bancário"}
                  </li>
                ))}
              </ul>
            </details>
            {!!pending.length && (
              <button
                className="text-button"
                onClick={() =>
                  review(
                    pending[0].id,
                    pending.map((d) => d.id),
                  )
                }
              >
                Conferir pendentes selecionados
              </button>
            )}
          </div>
        </div>
      )}
      <p className="field-help">
        A exportação inclui somente os documentos selecionados e conferidos.
        Isso não confirma o recebimento de todos os documentos do mês.
      </p>
      {done && (
        <div className="notice success" role="status">
          <Check size={18} /> Download preparado com dados de demonstração.
        </div>
      )}
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div className="modal-footer">
        <button className="button secondary-button" onClick={close}>
          Voltar
        </button>
        <button
          className="button primary"
          disabled={!included.length || busy}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              await exportFiles(included, format);
              exported(included.map((d) => d.id));
              setDone(true);
            } catch {
              setError(
                "Não foi possível preparar o download. Tente novamente.",
              );
            } finally {
              setBusy(false);
            }
          }}
        >
          <Download size={17} />
          {busy ? "Preparando arquivos…" : "Baixar arquivos"}
        </button>
      </div>
    </Modal>
  );
}
