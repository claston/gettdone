"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, Building2 } from "lucide-react";
import {
  createOrganizationService,
  type OrganizationCatalog,
} from "@/data/organization-service";
import styles from "./central.module.css";
const organization = createOrganizationService();
export function CentralCompanies() {
  const [catalog, setCatalog] = useState<OrganizationCatalog | null>(null);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [tax, setTax] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    void organization
      .catalog(abort.signal)
      .then(setCatalog)
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message);
      });
    return () => abort.abort();
  }, []);
  return (
    <>
      <div className={styles.heading}>
        <div>
          <span className={styles.eyebrow}>Central Financeira</span>
          <h1>Suas empresas</h1>
          <p>
            Escolha uma empresa para consultar movimentações ou importar
            extratos.
          </p>
        </div>
      </div>
      {error && (
        <p role="alert" className={styles.notice}>
          {error}
        </p>
      )}
      {!catalog ? (
        <p role="status">Carregando empresas…</p>
      ) : (
        <div className={styles.companies}>
          {catalog.clients.map((client) => (
            <Link
              key={client.id}
              href={`/central/${client.id}`}
              className={styles.company}
            >
              <Building2 size={25} />
              <div>
                <h2>{client.name}</h2>
                <p>{client.trade_name || "Movimentações e extratos"}</p>
              </div>
              <ArrowRight size={20} />
            </Link>
          ))}
        </div>
      )}
      <details className={styles.card}>
        <summary>Adicionar empresa</summary>
        <form
          className={styles.form}
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              await organization.saveClient({
                name,
                tax_id: tax || null,
                trade_name: "",
              });
              setCatalog(await organization.catalog());
              setName("");
              setTax("");
            } catch (e) {
              setError(
                e instanceof Error
                  ? e.message
                  : "Não foi possível salvar a empresa.",
              );
            } finally {
              setBusy(false);
            }
          }}
        >
          <label>
            Nome da empresa
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            CPF ou CNPJ
            <input value={tax} onChange={(e) => setTax(e.target.value)} />
          </label>
          <button className={styles.primary} disabled={busy}>
            Adicionar empresa
          </button>
        </form>
      </details>
    </>
  );
}
