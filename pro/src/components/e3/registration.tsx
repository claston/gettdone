import { useState } from "react";
import { createOrganizationService } from "@/data/organization-service";
import { Modal } from "./modal";
const organization = createOrganizationService();
export function Registration({
  kind,
  client,
  saved,
  close,
}: {
  kind: "client" | "account";
  client: string;
  saved(id: string): Promise<void>;
  close(): void;
}) {
  const [name, setName] = useState(""),
    [number, setNumber] = useState(""),
    [bank, setBank] = useState(""),
    [branch, setBranch] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return (
    <Modal
      title={
        kind === "client" ? "Cadastrar cliente" : "Cadastrar conta bancária"
      }
      busy={busy}
      close={close}
    >
      <form
        className="e3-form"
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          try {
            const entity =
              kind === "client"
                ? await organization.saveClient({
                    name: name.trim(),
                    trade_name: "",
                    tax_id: null,
                  })
                : await organization.saveAccount({
                    client_id: client,
                    name: name.trim(),
                    account_number: number.trim(),
                    bank_code: bank.trim(),
                    branch: branch.trim(),
                  });
            await saved(entity.id);
            close();
          } catch (e) {
            setError(
              e instanceof Error
                ? e.message
                : "Não foi possível salvar o cadastro.",
            );
          } finally {
            setBusy(false);
          }
        }}
      >
        <label>
          Nome
          <input
            required
            value={name}
            disabled={busy}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        {kind === "account" && (
          <>
            <label>
              Número da conta
              <input
                required
                value={number}
                disabled={busy}
                onChange={(e) => setNumber(e.target.value)}
              />
            </label>
            <div className="w-identification">
              <label>
                Código do banco
                <input
                  value={bank}
                  disabled={busy}
                  onChange={(e) => setBank(e.target.value)}
                />
              </label>
              <label>
                Agência
                <input
                  value={branch}
                  disabled={busy}
                  onChange={(e) => setBranch(e.target.value)}
                />
              </label>
            </div>
          </>
        )}
        {error && (
          <p className="w-error" role="alert">
            {error}
          </p>
        )}
        <div className="w-dialog-actions">
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={close}
          >
            Cancelar
          </button>
          <button
            className="button primary"
            disabled={
              busy || !name.trim() || (kind === "account" && !number.trim())
            }
          >
            {busy ? "Salvando…" : "Salvar cadastro"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
