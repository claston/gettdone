import { useState } from "react";
import { Download, FileText } from "lucide-react";
import { PdfPreview } from "../PdfPreview";
import {
  asPreview,
  download,
  originalBlob,
  sourcePage,
  sourceText,
} from "./files";
import type { Source } from "./model";

export function Origin({ source, lineId }: { source: Source; lineId: string }) {
  const line = source.lines.find((l) => l.id === lineId) ?? source.lines[0];
  const [full, setFull] = useState(false);
  const [error, setError] = useState("");
  return (
    <section className="d-origin" aria-label="Origem da informação">
      <header>
        <span>
          <FileText size={16} />
          <strong>Origem verificável</strong>
        </span>
        <button
          className="icon-button"
          aria-label="Baixar arquivo original"
          onClick={async () => {
            try {
              download(await originalBlob(source), source.name);
            } catch {
              setError(
                "Não foi possível preparar o original. Tente novamente.",
              );
            }
          }}
        >
          <Download size={17} />
        </button>
      </header>
      <div className="d-origin-caption">
        <strong>{source.name}</strong>
        <span>
          {source.format} ·{" "}
          {source.format === "PDF"
            ? `Página ${sourcePage(source, lineId)}`
            : "Trecho correspondente"}{" "}
          · dados fictícios
        </span>
      </div>
      <div className="d-source-excerpt">
        <span className="d-overline">TRECHO CORRESPONDENTE</span>
        <h4>{line.label}</h4>
        <dl>
          {Object.entries(line.fields)
            .filter(([key]) => key !== "Valor em centavos")
            .map(([key, value]) => (
              <div key={key}>
                <dt>{key}</dt>
                <dd>
                  <mark>{value}</mark>
                </dd>
              </div>
            ))}
        </dl>
      </div>
      <button className="d-source-toggle" onClick={() => setFull(!full)}>
        {full ? "Ocultar arquivo integral" : "Abrir arquivo integral"}
      </button>
      {full &&
        (source.format === "PDF" ? (
          <div className="d-source-pdf">
            <PdfPreview
              key={`${source.id}-${lineId}`}
              doc={asPreview(source)}
              initialPage={sourcePage(source, lineId)}
            />
          </div>
        ) : source.format === "XLSX" ? (
          <div className="d-source-sheet">
            <table>
              <caption>Planilha original de demonstração</caption>
              <tbody>
                {source.lines.map((l) => (
                  <tr key={l.id}>
                    {Object.values(l.fields).map((value, i) => (
                      <td key={i}>{value}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <pre className="d-raw-source" aria-label="Conteúdo original">
            {sourceText(source)}
          </pre>
        ))}
      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}
      <p className="d-origin-note">
        O original permanece como foi recebido. Correções e relações são
        registradas separadamente.
      </p>
    </section>
  );
}
