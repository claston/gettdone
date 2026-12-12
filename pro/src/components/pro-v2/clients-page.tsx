"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Plus, Search, Pencil } from "lucide-react";
import { ClientForm } from "@/components/clients-page";
import {
  organizationService,
  type OrganizationClient,
} from "@/data/organization-service";
import { companyFinancialUrl } from "@/domain/pro-v2-navigation";
import { useWorkspace } from "./workspace-context";
import styles from "./pro-v2.module.css";

export function WorkspaceClientsPage() {
  const { catalog, error, refresh, financialVisits } = useWorkspace();
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<OrganizationClient | "new" | null>(
    null,
  );
  const trigger = useRef<HTMLButtonElement | null>(null);
  const normalize = (value: string) =>
    value
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase("pt-BR");
  const term = normalize(query.trim());
  const clients =
    catalog?.clients
      .filter(
        (client) =>
          normalize(
            `${client.name} ${client.trade_name} ${client.tax_id ?? ""}`,
          ).includes(term) ||
          Boolean(
            /^[\d./\-\s]+$/.test(term) &&
            term.replace(/\D/g, "") &&
            client.tax_id?.includes(term.replace(/\D/g, "")),
          ),
      )
      .sort((a, b) => a.name.localeCompare(b.name, "pt-BR")) ?? [];
  function closeForm() {
    setEditing(null);
    trigger.current?.focus();
  }
  return (
    <main className={styles.page}>
      <header className={styles.heading}>
        <div>
          <span className={styles.eyebrow}>Visão do escritório</span>
          <h1>Clientes</h1>
        </div>
        <button
          className={styles.primary}
          onClick={(event) => {
            trigger.current = event.currentTarget;
            setEditing("new");
          }}
        >
          <Plus size={16} />
          Adicionar cliente
        </button>
      </header>
      {editing && (
        <ClientEditor onClose={closeForm} editing={editing !== "new"}>
          <ClientForm
            key={editing === "new" ? "new" : editing.id}
            client={editing === "new" ? undefined : editing}
            service={organizationService}
            onCancel={closeForm}
            onSaved={() => {
              closeForm();
              refresh();
            }}
          />
        </ClientEditor>
      )}
      <div className={styles.tableTools}>
        <label className={styles.search}>
          <Search size={17} />
          <input
            type="search"
            aria-label="Buscar cliente"
            placeholder="Buscar por nome, CPF ou CNPJ"
            value={query}
            maxLength={160}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        {catalog && (
          <span>
            {clients.length} {clients.length === 1 ? "cliente" : "clientes"}
          </span>
        )}
      </div>
      {error ? (
        <div className={styles.notice} role="alert">
          <p>{error}</p>
          <button className={styles.button} onClick={refresh}>
            Tentar novamente
          </button>
        </div>
      ) : !catalog ? (
        <p role="status">Carregando clientes…</p>
      ) : (
        <>
          <div
            className={styles.tableScroll}
            tabIndex={0}
            role="region"
            aria-label="Carteira de clientes"
          >
            <table className={`${styles.table} ${styles.clientsTable}`}>
              <thead>
                <tr>
                  <th>Empresa</th>
                  <th>CPF / CNPJ</th>
                  <th>Contas cadastradas</th>
                  <th>Consultar</th>
                </tr>
              </thead>
              <tbody>
                {clients.map((client) => (
                  <tr key={client.id}>
                    <td>
                      <Link
                        className={styles.clientName}
                        href={companyFinancialUrl(
                          client.id,
                          financialVisits.get(client.id),
                        )}
                      >
                        <span className={styles.avatar} aria-hidden="true">
                          {client.name
                            .split(/\s+/)
                            .slice(0, 2)
                            .map((word) => word[0])
                            .join("")}
                        </span>
                        <span>
                          <strong>{client.name}</strong>
                          {client.trade_name && (
                            <small>{client.trade_name}</small>
                          )}
                        </span>
                      </Link>
                    </td>
                    <td>{client.tax_id || "Não informado"}</td>
                    <td>
                      {
                        catalog.accounts.filter(
                          (account) => account.client_id === client.id,
                        ).length
                      }
                    </td>
                    <td>
                      <div className={styles.rowActions}>
                        <Link
                          href={companyFinancialUrl(
                            client.id,
                            financialVisits.get(client.id),
                          )}
                        >
                          Financeiro
                        </Link>
                        <Link
                          href={`/documents?client=${encodeURIComponent(client.id)}`}
                        >
                          Documentos
                        </Link>
                        <button
                          className={styles.iconButton}
                          aria-label={`Editar ${client.name}`}
                          onClick={(event) => {
                            trigger.current = event.currentTarget;
                            setEditing(client);
                          }}
                        >
                          <Pencil size={15} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!clients.length && (
            <p className={styles.empty} role="status">
              {query
                ? "Nenhum cliente encontrado."
                : "Nenhum cliente cadastrado."}
            </p>
          )}
        </>
      )}
      <p className={styles.footnote}>
        A carteira reúne as empresas do escritório. O Conversor pode ser usado
        sem cadastrar um cliente.
      </p>
    </main>
  );
}

function ClientEditor({
  children,
  onClose,
  editing,
}: {
  children: React.ReactNode;
  onClose(): void;
  editing: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className={styles.clientDialog}
      aria-label={editing ? "Editar cliente" : "Adicionar cliente"}
      onCancel={(event) => {
        event.preventDefault();
        if (!dialog.current?.querySelector("fieldset:disabled")) onClose();
      }}
    >
      {children}
    </dialog>
  );
}
