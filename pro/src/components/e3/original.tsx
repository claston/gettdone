"use client";
import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { centralService } from "@/data/central-service";
import { saveBlob } from "./api";
import type {
  PdfNavigationRequest,
  PdfReadingPosition,
} from "@/components/workspace/source-location";
import type { PdfReviewControls } from "@/components/workspace/pdf-interactions";
const PdfViewer = dynamic(
  () => import("@/components/workspace/pdf-canvas-viewer"),
  {
    ssr: false,
    loading: () => <p role="status">Carregando visualização…</p>,
  },
);

export function Original({
  batch,
  job,
  filename,
  page = 1,
  onPage,
  navigation = null,
  onReadingPosition,
  review,
  selectText = false,
}: {
  batch: string;
  job: string;
  filename: string;
  page?: number;
  onPage?(page: number): void;
  navigation?: PdfNavigationRequest | null;
  onReadingPosition?(position: PdfReadingPosition): void;
  review?: PdfReviewControls;
  selectText?: boolean;
}) {
  const [blob, setBlob] = useState<Blob | null>(null),
    [url, setUrl] = useState(""),
    [text, setText] = useState(""),
    [error, setError] = useState(""),
    [retry, setRetry] = useState(0);
  const [position, setPosition] = useState({ requested: page, current: page });
  useEffect(() => {
    let active = true;
    let objectUrl: string | undefined;
    centralService
      .original(batch, job)
      .then(async (value) => {
        const content = /\.(csv|ofx|xml|txt)$/i.test(filename)
          ? await value.text()
          : "";
        if (active) {
          objectUrl = URL.createObjectURL(value);
          setUrl(objectUrl);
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
      if (objectUrl) URL.revokeObjectURL(objectUrl);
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
            key={`${retry}:${onPage ? "controlled" : page}`}
            blob={blob}
            url={url}
            name={filename}
            page={
              onPage || position.requested !== page ? page : position.current
            }
            onPage={
              onPage ?? ((current) => setPosition({ requested: page, current }))
            }
            navigation={navigation}
            review={selectText ? undefined : review}
            selectText={selectText}
            onReadingPosition={onReadingPosition}
            retry={() => setRetry((n) => n + 1)}
            onAvailability={() => {}}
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
