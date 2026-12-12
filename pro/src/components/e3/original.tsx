"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { centralService } from "@/data/central-service";
import { saveBlob } from "./api";
const PdfViewer = dynamic(() => import("@/components/simple-pdf-viewer"), {
  ssr: false,
  loading: () => <p role="status">Carregando visualização…</p>,
});

export function Original({
  batch,
  job,
  filename,
  page = 1,
}: {
  batch: string;
  job: string;
  filename: string;
  page?: number;
}) {
  const [blob, setBlob] = useState<Blob | null>(null),
    [text, setText] = useState(""),
    [error, setError] = useState(""),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    centralService
      .original(batch, job)
      .then(async (value) => {
        const content = /\.(csv|ofx|xml|txt)$/i.test(filename)
          ? await value.text()
          : "";
        if (active) {
          setBlob(value);
          setText(content);
          setError("");
        }
      })
      .catch(() => {
        if (active)
          setError("Não foi possível carregar o original. Tente novamente.");
      });
    return () => {
      active = false;
    };
  }, [batch, job, filename, retry]);
  return (
    <section className="w-original" aria-label="Documento original">
      <div className="w-original-toolbar">
        <strong>Original preservado</strong>
        <button
          className="button"
          disabled={!blob}
          onClick={() => blob && saveBlob(blob, filename)}
        >
          <Download size={16} />
          Baixar original
        </button>
      </div>
      {error ? (
        <div className="w-notice" role="alert">
          <p>{error}</p>
          <button className="button" onClick={() => setRetry((n) => n + 1)}>
            <RefreshCw size={15} />
            Tentar novamente
          </button>
        </div>
      ) : !blob ? (
        <p role="status">Carregando original…</p>
      ) : /\.pdf$/i.test(filename) ? (
        <div className="e3-pdf">
          <PdfViewer
            key={`${page}:${retry}`}
            blob={blob}
            initialPage={page}
            reload={() => setRetry((n) => n + 1)}
            hint="Compare os dados extraídos com o documento original."
          />
        </div>
      ) : text ? (
        <pre>{text}</pre>
      ) : (
        <p>
          O arquivo recebido foi preservado. Use “Baixar original” para abrir
          este formato.
        </p>
      )}
    </section>
  );
}
