"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useProSession } from "@/components/pro-session-gate";
import { WorkspaceScreen } from "@/components/workspace/workspace-screen";
import { createHttpWorkspaceRepository } from "@/data/http-workspace-repository";
import { documentsService, type DocumentItem } from "@/data/documents-service";
import { organizationService } from "@/data/organization-service";
import { officeService } from "@/data/office-service";
import { searchDocuments } from "@/domain/document-presentation";
import { saveWorkSession, type WorkSession } from "@/domain/work-session";
import { useWorkSession } from "./use-work-session";

export function WorkReview() {
  const { user } = useProSession();
  const session = useWorkSession(user.user_id);
  if (!session)
    return (
      <main>
        <h1>Selecione os documentos para revisar</h1>
        <Link href="/work">Abrir fila de trabalho</Link>
      </main>
    );
  return <Sequence key={user.user_id} initial={session} owner={user.user_id} />;
}

function Sequence({ initial, owner }: { initial: WorkSession; owner: string }) {
  const router = useRouter();
  const session = useRef(initial);
  const [context, setContext] = useState<{
    names: Record<string, string>;
    documents: DocumentItem[];
  } | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      searchDocuments(documentsService, "", "", abort.signal),
      organizationService.catalog(abort.signal),
    ])
      .then(([documents, catalog]) => {
        if (abort.signal.aborted) return;
        if (
          initial.items.some(
            (item) =>
              !documents.some(
                (doc) => doc.job_id === item.jobId && !doc.is_expired,
              ),
          )
        )
          throw new Error(
            "Um documento da seleção não está mais disponível. Volte à fila para conferir.",
          );
        setContext({
          documents,
          names: Object.fromEntries(
            initial.items.map((item) => {
              const document = documents.find(
                (doc) => doc.job_id === item.jobId,
              )!;
              return [
                item.jobId,
                catalog.clients.find(
                  (client) => client.id === document.context.client_id,
                )?.name ?? "Sem cliente identificado",
              ];
            }),
          ),
        });
      })
      .catch((error) => {
        if (!abort.signal.aborted) setError(error.message);
      });
    return () => abort.abort();
  }, [initial]);
  const repository = useMemo(() => {
    const base = createHttpWorkspaceRepository({
      apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "/",
      selection: initial.items,
    });
    return {
      ...base,
      async getBatch(id: string) {
        const batch = await base.getBatch(id);
        return {
          ...batch,
          conversions: batch.conversions.map((conversion) => {
            const document = context?.documents.find(
              (item) => item.job_id === conversion.id,
            );
            return document &&
              !document.is_bank &&
              document.verification?.status === "verified"
              ? {
                  ...conversion,
                  status: "REVIEWED" as const,
                  reviewStatus: "REVIEWED" as const,
                }
              : conversion;
          }),
        };
      },
      async markReviewed(id: string, contextVersion?: number) {
        const item = context?.documents.find((item) => item.job_id === id);
        if (item && !item.is_bank && item.source && item.verification) {
          const result = await officeService.verify(id, {
            source: item.source,
            expected_version: item.verification.version,
            operation_id: crypto.randomUUID(),
            status: "verified",
          });
          item.verification = result;
        } else await base.markReviewed(id, contextVersion);
      },
    };
  }, [initial, context]);
  const sequence = useMemo(
    () => ({
      ids: initial.items.map((item) => item.jobId),
      clientNames: context?.names ?? {},
      pages: initial.pages,
      onPages(pages: Record<string, number>) {
        session.current = { ...session.current, pages };
        saveWorkSession(owner, session.current);
      },
      onActive(id: string) {
        session.current = { ...session.current, active: id };
        saveWorkSession(owner, session.current);
      },
      onDeferred(id: string) {
        session.current = {
          ...session.current,
          deferred: [...new Set([...session.current.deferred, id])],
        };
        saveWorkSession(owner, session.current);
      },
      onReturn() {
        router.push(
          `/work${session.current.query ? `?${session.current.query}` : ""}`,
        );
      },
    }),
    [initial, context, owner, router],
  );
  if (error)
    return (
      <main>
        <p role="alert">{error}</p>
        <Link href="/work">Voltar à fila</Link>
      </main>
    );
  if (!context) return <p>Conferindo acesso aos documentos…</p>;
  return (
    <WorkspaceScreen
      batchId="work-selection"
      initialConversionId={initial.active}
      repository={repository}
      returnTo={`/work?${initial.query}`}
      conversionHref={() => "/work-review"}
      sequence={sequence}
    />
  );
}
