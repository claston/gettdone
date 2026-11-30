import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Minus, Plus } from "lucide-react";
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { pdfBytes, download } from "./files";
import type { Document } from "./data";
GlobalWorkerOptions.workerSrc = workerUrl;
const cache = new Map<string, Uint8Array>();
function source(doc: Document) {
  if (!cache.has(doc.id)) cache.set(doc.id, pdfBytes(doc));
  return cache.get(doc.id)!;
}

export function PdfPreview({
  doc,
  initialPage = 1,
}: {
  doc: Document;
  initialPage?: number;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const container = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);
  const [width, setWidth] = useState(530);
  const [page, setPage] = useState(initialPage);
  const [pages, setPages] = useState(1);
  const [error, setError] = useState(false);
  const [ready, setReady] = useState(false);
  const bytes = source(doc);
  useEffect(() => {
    const observer = new ResizeObserver((entries) =>
      setWidth(entries[0].contentRect.width),
    );
    if (container.current) observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    let cancelled = false;
    setReady(false);
    setError(false);
    const loading = getDocument({
      data: bytes.slice(),
      isEvalSupported: false,
      useSystemFonts: true,
    });
    void (async () => {
      try {
        const pdf = await loading.promise;
        if (cancelled) return;
        setPages(pdf.numPages);
        const pdfPage = await pdf.getPage(Math.min(page, pdf.numPages));
        if (cancelled || !canvas.current) return;
        const natural = pdfPage.getViewport({ scale: 1 });
        const viewport = pdfPage.getViewport({
          scale: (Math.max(200, width - 32) / natural.width) * zoom,
        });
        const ctx = canvas.current.getContext("2d")!;
        canvas.current.width = viewport.width * 2;
        canvas.current.height = viewport.height * 2;
        canvas.current.style.width = `${viewport.width}px`;
        canvas.current.style.height = `${viewport.height}px`;
        await pdfPage.render({
          canvasContext: ctx,
          viewport,
          transform: [2, 0, 0, 2, 0, 0],
        }).promise;
        if (!cancelled) setReady(true);
      } catch {
        if (!cancelled) setError(true);
      }
    })();
    return () => {
      cancelled = true;
      void loading.destroy();
    };
  }, [bytes, width, zoom, page]);
  return (
    <section
      className="pdf-preview"
      aria-label="Documento original"
      data-ready={ready}
    >
      <div className="pdf-toolbar">
        <span>Original · PDF</span>
        <div className="inline-actions">
          <button
            className="icon-button"
            aria-label="Reduzir PDF"
            disabled={zoom <= 0.7}
            onClick={() => setZoom((z) => z - 0.15)}
          >
            <Minus size={16} />
          </button>
          <span className="zoom-label">{Math.round(zoom * 100)}%</span>
          <button
            className="icon-button"
            aria-label="Ampliar PDF"
            disabled={zoom >= 1.6}
            onClick={() => setZoom((z) => z + 0.15)}
          >
            <Plus size={16} />
          </button>
          <button
            className="icon-button"
            aria-label="Baixar original"
            onClick={() =>
              download(
                new Blob([bytes.slice()], { type: "application/pdf" }),
                doc.name,
              )
            }
          >
            <Download size={16} />
          </button>
        </div>
      </div>
      <div className="pdf-paper" ref={container}>
        {error ? (
          <div className="pdf-error">
            <strong>Não foi possível exibir este PDF.</strong>
            <p>Baixe o original para verificar o arquivo.</p>
            <button
              onClick={() =>
                download(
                  new Blob([bytes.slice()], { type: "application/pdf" }),
                  doc.name,
                )
              }
            >
              Baixar original
            </button>
          </div>
        ) : (
          <canvas
            ref={canvas}
            aria-label={`PDF original de ${doc.name}, página ${page}`}
          />
        )}
      </div>
      <div className="pdf-page-nav">
        {pages > 1 && (
          <button
            className="icon-button"
            aria-label="Página anterior do PDF"
            disabled={page === 1}
            onClick={() => setPage((p) => p - 1)}
          >
            <ChevronLeft size={16} />
          </button>
        )}
        <span>
          Página {page} de {pages}
        </span>
        {pages > 1 && (
          <button
            className="icon-button"
            aria-label="Próxima página do PDF"
            disabled={page === pages}
            onClick={() => setPage((p) => p + 1)}
          >
            <ChevronRight size={16} />
          </button>
        )}
      </div>
    </section>
  );
}
