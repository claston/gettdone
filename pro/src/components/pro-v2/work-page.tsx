"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useProSession } from "@/components/pro-session-gate";
import { documentsService, type DocumentItem } from "@/data/documents-service";
import {
  organizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import { documentKind, searchDocuments } from "@/domain/document-presentation";
import {
  saveWorkSession,
  workState,
  type WorkSession,
} from "@/domain/work-session";
import { useWorkSession } from "./use-work-session";
import styles from "./pro-v2.module.css";
import work from "./work.module.css";

const states = {
  attention: "Precisa de atenção",
  processing: "Em processamento",
  review: "A revisar",
  reviewed: "Revisado",
};

export function WorkPage() {
  const { user } = useProSession();
  const router = useRouter();
  const search = useSearchParams();
  const query = search.toString();
  const [snapshot, setSnapshot] = useState<{
    key: string;
    data?: DocumentItem[];
    error?: string;
  } | null>(null);
  const [catalog, setCatalog] = useState<OrganizationCatalog | null>(null);
  const [selectionOverride, setSelectionOverride] = useState<{
    query: string;
    ids: string[];
  } | null>(null);
  const session = useWorkSession(user.user_id);
  const selection =
    selectionOverride?.query === query
      ? selectionOverride.ids
      : session?.query === query
        ? session.items.map((item) => item.jobId)
        : [];
  const setSelection = (value: string[] | ((current: string[]) => string[])) =>
    setSelectionOverride({
      query,
      ids: typeof value === "function" ? value(selection) : value,
    });
  const [attempt, setAttempt] = useState(0);
  const key = `${query}:${attempt}`;
  const data = snapshot?.key === key ? (snapshot.data ?? null) : null;
  const error = snapshot?.key === key ? snapshot.error : null;
  useEffect(() => {
    const abort = new AbortController();
    const filters = new URLSearchParams(query);
    const needle = filters.get("q") ?? "";
    ["q", "state", "order", "review"].forEach((key) => filters.delete(key));
    Promise.all([
      searchDocuments(
        documentsService,
        filters.toString(),
        needle,
        abort.signal,
      ),
      organizationService.catalog(abort.signal),
    ])
      .then(([items, catalog]) => {
        if (!abort.signal.aborted) {
          setSnapshot({ key, data: items });
          setCatalog(catalog);
        }
      })
      .catch((error) => {
        if (!abort.signal.aborted) setSnapshot({ key, error: error.message });
      });
    return () => abort.abort();
  }, [query, key]);
  useEffect(() => {
    if (data && session?.query === query)
      requestAnimationFrame(() => window.scrollTo(0, session.scroll));
  }, [data, session, query]);
  function filter(key: string, value: string) {
    const next = new URLSearchParams(query);
    if (value) next.set(key, value);
    else next.delete(key);
    router.replace(`/work?${next}`, { scroll: false });
  }
  const visible = (data ?? [])
    .filter(
      (item) => !search.get("state") || workState(item) === search.get("state"),
    )
    .sort((a, b) =>
      search.get("order") === "filename"
        ? a.filename.localeCompare(b.filename, "pt-BR")
        : b.created_at.localeCompare(a.created_at),
    );
  const selected = visible.filter((item) => selection.includes(item.job_id));
  function start() {
    if (!selected.length) return;
    const next: WorkSession = {
      version: 1,
      items: selected.map((item) => ({
        jobId: item.job_id,
        batchId: item.batch_id,
        clientId: item.context.client_id,
        filename: item.filename,
      })),
      active: selected[0].job_id,
      deferred: [],
      query,
      scroll: window.scrollY,
    };
    saveWorkSession(user.user_id, next);
    router.push("/work-review");
  }
  return (
    <main className={styles.page}>
      <header className={work.heading}>
        <div>
          <span>Escritório · documentos</span>
          <h1>Trabalho</h1>
          <p>Selecione os documentos e confira um após o outro.</p>
        </div>
        <Link className="secondary-button" href="/conversions">
          Enviar documentos
        </Link>
      </header>
      <div className={work.filters}>
        <label>
          Cliente
          <select
            value={search.get("client") ?? ""}
            onChange={(e) => filter("client", e.target.value)}
          >
            <option value="">Todos os clientes</option>
            <option value="unassigned">Sem cliente identificado</option>
            {catalog?.clients.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Período
          <select
            value={search.get("month") === "unknown" ? "unknown" : "known"}
            onChange={(e) =>
              filter("month", e.target.value === "unknown" ? "unknown" : "")
            }
          >
            <option value="known">Todos ou selecionar mês</option>
            <option value="unknown">Período não identificado</option>
          </select>
        </label>
        {search.get("month") !== "unknown" && (
          <label>
            Mês
            <input
              type="month"
              value={search.get("month") ?? ""}
              onChange={(e) => filter("month", e.target.value)}
            />
          </label>
        )}
        <label>
          Tipo
          <select
            value={search.get("type") ?? "all"}
            onChange={(e) => filter("type", e.target.value)}
          >
            <option value="all">Todos os tipos</option>
            <option value="statements">Extratos</option>
            <option value="receipts">Comprovantes</option>
            <option value="invoices">Notas fiscais</option>
            <option value="unclassified">Outros documentos</option>
          </select>
        </label>
        <label>
          Situação
          <select
            value={search.get("state") ?? ""}
            onChange={(e) => filter("state", e.target.value)}
          >
            <option value="">Todas as situações</option>
            {Object.entries(states).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Pesquisar arquivos
          <input
            type="search"
            value={search.get("q") ?? ""}
            onChange={(e) => filter("q", e.target.value)}
          />
        </label>
        <label>
          Ordem
          <select
            value={search.get("order") ?? "recent"}
            onChange={(e) => filter("order", e.target.value)}
          >
            <option value="recent">Mais recentes</option>
            <option value="filename">Nome do arquivo</option>
          </select>
        </label>
      </div>
      <div className={work.actions}>
        <strong>
          {selected.length}{" "}
          {selected.length === 1 ? "selecionado" : "selecionados"} ·{" "}
          {visible.length}{" "}
          {visible.length === 1
            ? "documento carregado"
            : "documentos carregados"}
        </strong>
        <button
          className="primary-button"
          disabled={!selected.length || selected.length > 100}
          onClick={start}
        >
          Revisar seleção
        </button>
        {session && (
          <button
            className="secondary-button"
            onClick={() => router.push("/work-review")}
          >
            Retomar sequência
          </button>
        )}
        <small>
          Até 100 documentos por sequência. Retomada neste navegador e nesta
          sessão.
        </small>
      </div>
      {error && (
        <p role="alert">
          {error}{" "}
          <button onClick={() => setAttempt((value) => value + 1)}>
            Tentar novamente
          </button>
        </p>
      )}
      {!data && !error && <p role="status">Carregando documentos…</p>}
      <div className={work.table}>
        <table>
          <thead>
            <tr>
              <th>
                <input
                  type="checkbox"
                  aria-label="Selecionar documentos carregados"
                  checked={
                    !!visible.length &&
                    visible.every((item) => selection.includes(item.job_id))
                  }
                  onChange={(e) =>
                    setSelection(
                      e.target.checked
                        ? visible.slice(0, 100).map((item) => item.job_id)
                        : [],
                    )
                  }
                />
              </th>
              <th>Arquivo</th>
              <th>Cliente</th>
              <th>Período do documento</th>
              <th>Situação</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((item) => (
              <tr key={item.job_id}>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Selecionar ${item.filename}`}
                    checked={selection.includes(item.job_id)}
                    onChange={(e) =>
                      setSelection((current) =>
                        e.target.checked
                          ? [...current, item.job_id]
                          : current.filter((id) => id !== item.job_id),
                      )
                    }
                  />
                </td>
                <td>
                  <strong>{item.filename}</strong>
                  <small>{documentKind(item)}</small>
                </td>
                <td>
                  {catalog?.clients.find(
                    (client) => client.id === item.context.client_id,
                  )?.name ?? "Sem cliente identificado"}
                </td>
                <td>
                  {item.movement_start_date
                    ? `${item.movement_start_date} a ${item.movement_end_date ?? item.movement_start_date}`
                    : "Não identificado"}
                </td>
                <td>{states[workState(item)]}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && !visible.length && <p>Nenhum documento neste recorte.</p>}
    </main>
  );
}
