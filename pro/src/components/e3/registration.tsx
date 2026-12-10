import { useEffect, useId, useRef, useState } from "react";
import {
  organizationService,
  type DocumentAccountDraft,
  type DocumentClientDraft,
  type OrganizationClient,
  type OrganizationSuggestions,
} from "@/data/organization-service";

export const NEW_DOCUMENT_CLIENT = "__new_document_client__";

type RegistrationProps = { close(): void; returnFocusTo: HTMLButtonElement } & (
  | {
      kind: "client";
      batchId: string;
      jobId: string;
      clients: OrganizationClient[];
      useExisting(id: string): void;
      useDraft(draft: DocumentClientDraft): void;
    }
  | { kind: "account"; useDraft(draft: DocumentAccountDraft): void }
);

function nameKey(value: string) {
  return value
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ");
}

export function Registration(props: RegistrationProps) {
  const { kind, close, returnFocusTo } = props;
  const titleId = useId();
  const nameInput = useRef<HTMLInputElement>(null);
  const batchId = kind === "client" ? props.batchId : "";
  const jobId = kind === "client" ? props.jobId : "";
  const [suggestions, setSuggestions] = useState<OrganizationSuggestions>();
  const [editedName, setName] = useState<string>();
  const [taxId, setTaxId] = useState("");
  const [number, setNumber] = useState("");
  const [bank, setBank] = useState("");
  const [branch, setBranch] = useState("");
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    nameInput.current?.focus();
  }, []);
  function finish() {
    close();
    requestAnimationFrame(() => returnFocusTo.focus());
  }
  useEffect(() => {
    if (!batchId || !jobId) return;
    let active = true;
    void organizationService
      .suggestions(batchId, jobId)
      .then((result) => {
        if (active) setSuggestions(result);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [batchId, jobId]);
  const name = editedName ?? suggestions?.holder_name ?? "";
  const key = nameKey(name);
  const matches =
    kind === "client"
      ? props.clients.filter(
          (client) =>
            (key &&
              [client.name, client.trade_name].some(
                (value) => nameKey(value) === key,
              )) ||
            (editedName === undefined &&
              suggestions?.clients?.some((match) => match.id === client.id)),
        )
      : [];

  return (
    <form
      className="e3-form e3-registration"
      aria-labelledby={titleId}
      onSubmit={(event) => {
        event.preventDefault();
        if (kind === "client") {
          props.useDraft({
            name: name.trim(),
            tax_id: taxId.trim(),
            confirm_same_name: confirm,
          });
        } else {
          props.useDraft({
            name: name.trim(),
            account_number: number.trim(),
            bank_code: bank.trim(),
            branch: branch.trim(),
          });
        }
        finish();
      }}
    >
      <h2 id={titleId}>
        {kind === "client" ? "Cadastrar cliente" : "Cadastrar conta bancária"}
      </h2>
      <label>
        Nome
        <input
          required
          ref={nameInput}
          maxLength={160}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            setConfirm(false);
          }}
        />
      </label>
      {kind === "client" && (
        <>
          <label>
            CPF/CNPJ (opcional)
            <input
              maxLength={30}
              value={taxId}
              onChange={(e) => {
                setTaxId(e.target.value);
                setConfirm(false);
              }}
            />
          </label>
          {matches.length > 0 && (
            <div>
              <p className="w-notice">Confira os cadastros existentes.</p>
              {matches.map((client) => (
                <button
                  key={client.id}
                  type="button"
                  className="text-button"
                  onClick={() => {
                    props.useExisting(client.id);
                    finish();
                  }}
                >
                  Usar {client.name} · {client.tax_id || "Sem CPF/CNPJ"}
                </button>
              ))}
              <label className="inline-actions">
                <input
                  type="checkbox"
                  checked={confirm}
                  onChange={(e) => setConfirm(e.target.checked)}
                />
                É outro cliente
              </label>
            </div>
          )}
        </>
      )}
      {kind === "account" && (
        <>
          <label>
            Número da conta
            <input
              required
              maxLength={80}
              value={number}
              onChange={(e) => setNumber(e.target.value)}
            />
          </label>
          <div className="w-identification">
            <label>
              Código do banco
              <input
                maxLength={20}
                value={bank}
                onChange={(e) => setBank(e.target.value)}
              />
            </label>
            <label>
              Agência
              <input
                maxLength={30}
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
              />
            </label>
          </div>
        </>
      )}
      <div className="w-dialog-actions">
        <button type="button" className="button" onClick={finish}>
          Cancelar
        </button>
        <button
          className="button primary"
          disabled={
            !name.trim() ||
            (kind === "account" && !number.trim()) ||
            (matches.length > 0 && !confirm)
          }
        >
          Usar neste documento
        </button>
      </div>
    </form>
  );
}
