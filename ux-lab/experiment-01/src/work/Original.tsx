import { PdfPreview } from "../PdfPreview";
import { originalData, originalBlob, previewDocument, download } from "./files";
import type { WorkDocument } from "./model";
export function Original({
  doc,
  page = 1,
}: {
  doc: WorkDocument;
  page?: number;
}) {
  const data = originalData(doc);
  if (data.startsWith("data:application/pdf"))
    return (
      <PdfPreview
        key={`${doc.id}:${page}`}
        doc={previewDocument(doc)}
        initialPage={page}
      />
    );
  return (
    <section className="w-original" aria-label="Documento original">
      <div className="w-original-toolbar">
        <strong>Original preservado</strong>
        <button
          className="button"
          onClick={() => download(originalBlob(doc), doc.name)}
        >
          Baixar original
        </button>
      </div>
      {data.startsWith("data:image/") ? (
        <img src={data} alt={`Original de ${doc.name}`} />
      ) : /\.(ofx|csv|xml|txt)$/i.test(doc.name) ? (
        <pre>
          {new TextDecoder().decode(
            Uint8Array.from(atob(data.split(",")[1]), (c) => c.charCodeAt(0)),
          )}
        </pre>
      ) : (
        <p>
          Este formato está disponível para download. O arquivo recebido foi
          preservado.
        </p>
      )}
    </section>
  );
}
