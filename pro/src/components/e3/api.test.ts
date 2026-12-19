import { expect, it, vi } from "vitest";
import { download } from "./api";

const request = vi.hoisted(() => vi.fn());

vi.mock("@/data/pro-api-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/data/pro-api-client")>()),
  createProApiClient: () => ({ request }),
}));

it("mostra o campo incompatível com o OFX e a alternativa de download", async () => {
  const detail = "O histórico ultrapassa 255 caracteres. Baixe o CSV ou XLSX.";
  request.mockResolvedValueOnce(Response.json({ detail }, { status: 400 }));
  await expect(
    download("/convert-report/an_test?format=ofx", "extrato.ofx"),
  ).rejects.toThrow(detail);
});
