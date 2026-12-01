import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DocumentsPage } from "./documents-page";
import type { DocumentsService, DocumentItem } from "@/data/documents-service";
import type { OrganizationService } from "@/data/organization-service";
import { receivedService } from "@/data/received-statements-service";

vi.mock("@/data/received-statements-service", () => ({
  receivedService: { confirm: vi.fn().mockResolvedValue({}), refresh: vi.fn() },
}));
beforeEach(() => vi.clearAllMocks());

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("../financial/fiscal-workspace", () => ({
  FiscalWorkspace: () => <p>Notas do cliente</p>,
}));
vi.mock("./document-conference", () => ({
  DocumentConference: ({
    initialDocument,
  }: {
    initialDocument?: DocumentItem;
  }) => (
    <p>
      Conferência de movimentos
      {initialDocument ? `: ${initialDocument.filename}` : ""}
    </p>
  ),
}));
const catalog = {
  clients: [
    { id: "client_a", name: "Cliente A", tax_id: null, trade_name: "" },
  ],
  accounts: [],
  periods: [],
};
const file: DocumentItem = {
  job_id: "job_a",
  batch_id: "batch_a",
  filename: "documento.pdf",
  category: "statements",
  status: "completed",
  is_expired: false,
  created_at: "2026-11-21T12:00:00Z",
  expires_at: "2099-01-01T00:00:00Z",
  movement_start_date: null,
  movement_end_date: null,
  review_url: "/review/batch_a/job_a",
  context: { client_id: null, account_id: null, period_ids: [], version: 0 },
};
function services(items = [file]) {
  return {
    service: {
      list: vi.fn().mockResolvedValue({ items, next_cursor: null }),
    } as DocumentsService,
    organization: {
      catalog: vi.fn().mockResolvedValue(catalog),
      organize: vi.fn().mockResolvedValue({}),
    } as unknown as OrganizationService,
  };
}

describe("Documentos", () => {
  it("oferece conferência pelo arquivo e mantém relações como consulta opcional", async () => {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open");
    };
    render(
      <DocumentsPage
        {...services()}
        clientId="client_a"
        financialCenterVisible
        v2Presentation
      />,
    );
    expect(
      screen.queryByRole("button", { name: "Conferência" }),
    ).not.toBeInTheDocument();
    fireEvent.click(
      await screen.findByRole("button", { name: "Consultar documento.pdf" }),
    );
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByRole("heading", { name: "Conferência documental" }),
    ).toBeVisible();
    expect(
      within(dialog).getByRole("region", {
        name: "Identificação e conferência",
      }),
    ).toBeVisible();
    expect(
      within(dialog).getByRole("link", { name: "Revisar dados extraídos" }),
    ).toHaveAttribute(
      "href",
      expect.stringContaining("/review/batch_a/job_a?return_to="),
    );
    expect(
      within(dialog).getByText("Detalhes do documento").parentElement,
    ).toHaveAttribute("open");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Voltar aos documentos" }),
    );
    expect(screen.getByRole("table")).toBeVisible();
  });
  it("não troca o documento aberto por outro quando a origem deixa de estar disponível", async () => {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open");
    };
    const props = services([
      file,
      { ...file, job_id: "other", filename: "outro.pdf" },
    ]);
    render(<DocumentsPage {...props} v2Presentation />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Consultar documento.pdf" }),
    );
    expect(screen.getByRole("dialog")).toHaveAccessibleName(
      "Documento: documento.pdf",
    );
    vi.mocked(props.service.list).mockResolvedValue({
      items: [{ ...file, job_id: "other", filename: "outro.pdf" }],
      next_cursor: null,
    });
    fireEvent(window, new Event("focus"));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("button", { name: "Consultar outro.pdf" }),
    ).toBeVisible();
  });

  it("mostra a tabela V2 sem detalhes permanentes nem contexto duplicado e mantém a busca ao fechar", async () => {
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
    HTMLDialogElement.prototype.close = function () {
      this.removeAttribute("open");
    };
    render(
      <DocumentsPage {...services()} clientId="client_a" v2Presentation />,
    );
    expect(await screen.findByRole("table")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Documentos" })).toBeVisible();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("navigation", { name: "Localização" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Trocar cliente")).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "documento" },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "Consultar documento.pdf" }),
    );
    expect(screen.getByRole("dialog")).toBeVisible();
    fireEvent.click(
      screen.getByRole("button", { name: "Voltar aos documentos" }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("searchbox")).toHaveValue("documento");
    expect(screen.getByRole("table")).toBeVisible();
  });

  it("oferece o filtro transversal de empresa e preserva entrega e conferência V2", async () => {
    const props = services();
    const { rerender } = render(<DocumentsPage {...props} v2Presentation />);
    fireEvent.change(
      await screen.findByLabelText("Empresa", { selector: "select" }),
      { target: { value: "client_a" } },
    );
    await waitFor(() =>
      expect(props.service.list).toHaveBeenLastCalledWith(
        "category=all&client_id=client_a",
        expect.any(AbortSignal),
      ),
    );
    rerender(
      <DocumentsPage
        {...props}
        v2Presentation
        clientId="client_a"
        financialCenterVisible
      />,
    );
    expect(
      screen.queryByLabelText("Empresa", { selector: "select" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByText("Outras consultas"));
    fireEvent.click(
      screen.getByRole("button", { name: "Relações documentais" }),
    );
    expect(screen.getByText("Conferência de movimentos")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Voltar à listagem" }));
    expect(
      screen.getByRole("button", { name: "Preparar entrega ZIP" }),
    ).toBeVisible();
  });

  it("reinicia a paginação e oculta resultados antigos ao mudar filtros sem recarregar clientes", async () => {
    const props = services();
    const list = vi.mocked(props.service.list);
    list.mockResolvedValueOnce({ items: [file], next_cursor: "next" });
    list.mockResolvedValueOnce({ items: [file], next_cursor: null });
    const { rerender } = render(
      <DocumentsPage {...props} clientId="client_a" />,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Próxima página" }),
    );
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith(
        "category=all&client_id=client_a&cursor=next",
        expect.any(AbortSignal),
      ),
    );
    await screen.findByRole("link", { name: "Revisar importação" });
    list.mockImplementationOnce(() => new Promise(() => {}));
    rerender(
      <DocumentsPage
        {...props}
        clientId="client_a"
        category="receipts"
        month="2026-08"
      />,
    );
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith(
        "category=receipts&month=2026-08&client_id=client_a",
        expect.any(AbortSignal),
      ),
    );
    expect(screen.getByText("Carregando documentos…")).toBeVisible();
    expect(
      screen.queryByRole("link", { name: "Revisar importação" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Página anterior" }),
    ).not.toBeInTheDocument();
    expect(props.organization.catalog).toHaveBeenCalledTimes(1);
    rerender(<DocumentsPage {...props} clientId="client_a" />);
    await waitFor(() =>
      expect(list).toHaveBeenLastCalledWith(
        "category=all&client_id=client_a",
        expect.any(AbortSignal),
      ),
    );
  });

  it("acompanha a visão indicada na URL sem recriar os filtros", async () => {
    const props = services();
    const { rerender } = render(
      <DocumentsPage {...props} clientId="client_a" initialView="files" />,
    );
    await screen.findByRole("link", { name: "Revisar importação" });
    rerender(
      <DocumentsPage {...props} clientId="client_a" initialView="delivery" />,
    );
    expect(
      screen.getByRole("heading", { name: "Preparar entrega" }),
    ).toBeVisible();
    rerender(
      <DocumentsPage {...props} clientId="client_a" initialView="files" />,
    );
    expect(
      screen.getByRole("heading", { name: "Arquivos recebidos" }),
    ).toBeVisible();
    expect(props.organization.catalog).toHaveBeenCalledTimes(1);
  });

  it("abre a conferência primeiro e permite partir de um documento sem misturar a entrega", async () => {
    const receipt = {
      ...file,
      category: "receipts" as const,
      is_bank: false,
      verification: {
        status: "verified" as const,
        version: 1,
        actor: "owner",
        updated_at: null,
        document_type: null,
      },
      context: { ...file.context, client_id: "client_a" },
    };
    render(
      <DocumentsPage
        {...services([receipt])}
        clientId="client_a"
        financialCenterVisible
      />,
    );
    expect(
      await screen.findByRole("link", { name: "Revisar importação" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Conferir pacote (0)" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("Trocar cliente").closest("details"),
    ).not.toHaveAttribute("open");
    fireEvent.click(screen.getByRole("button", { name: "Arquivos" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Comparar com movimentação" }),
    );
    expect(
      screen.getByText("Conferência de movimentos: documento.pdf"),
    ).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Entrega" }));
    expect(
      await screen.findByLabelText("Selecionar documento.pdf para o pacote"),
    ).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Arquivos" }));
    fireEvent.click(screen.getByRole("button", { name: "Entrega" }));
    expect(
      screen.getByRole("button", { name: "Conferir pacote (1)" }),
    ).toBeEnabled();
  });

  it("mantém a entrega ao mudar o mês e leva arquivos sem período para Arquivos", async () => {
    render(
      <DocumentsPage
        {...services()}
        clientId="client_a"
        initialView="delivery"
        month="2026-07"
        financialCenterVisible
      />,
    );
    await screen.findByLabelText("Mês de trabalho");
    fireEvent.click(screen.getByLabelText("Mês de trabalho"));
    fireEvent.click(screen.getByRole("button", { name: "Agosto" }));
    expect(push).toHaveBeenCalledWith(
      "/documents?client=client_a&month=2026-08&view=delivery",
      { scroll: false },
    );
    expect(
      screen.getByRole("link", { name: "Período a confirmar" }),
    ).toHaveAttribute(
      "href",
      "/documents?client=client_a&month=unknown&view=files",
    );
  });

  it("oferece mês e pacote diretamente no PRO sem liberação adicional", async () => {
    render(<DocumentsPage {...services()} clientId="client_a" />);
    await screen.findByRole("link", { name: "Revisar importação" });
    expect(screen.getByLabelText("Mês de trabalho")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Conferir pacote (0)" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Entrega" }));
    expect(
      screen.getByRole("button", { name: "Conferir pacote (0)" }),
    ).toBeVisible();
    expect(
      screen.getByRole("checkbox", {
        name: "Selecionar documento.pdf para o pacote",
      }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Conferir pacote (0)" }),
    ).toBeDisabled();
  });
  it.each(["all", "invoices"] as const)(
    "usa a importação comum sem painel fiscal separado em %s",
    async (category) => {
      render(
        <DocumentsPage
          {...services()}
          clientId="client_a"
          category={category}
        />,
      );
      await screen.findByRole("link", { name: "Revisar importação" });
      expect(screen.queryByText("Notas do cliente")).not.toBeInTheDocument();
      expect(
        screen.queryByRole("region", { name: "Notas fiscais importadas" }),
      ).not.toBeInTheDocument();
      fireEvent.click(
        screen.getByRole("button", { name: "Importar documentos" }),
      );
      expect(
        screen.getByRole("region", { name: "Importação de documentos" }),
      ).toBeVisible();
    },
  );
  it("abre um único painel de importação e mantém notas fiscais na categoria própria", async () => {
    render(
      <DocumentsPage
        {...services()}
        clientId="client_a"
        category="statements"
      />,
    );
    expect(
      screen.getByRole("button", { name: "Importar documentos" }),
    ).toBeDisabled();
    await screen.findByRole("link", { name: "Revisar importação" });
    fireEvent.click(
      screen.getByRole("button", { name: "Importar documentos" }),
    );
    const panel = screen.getByRole("region", {
      name: "Importação de documentos",
    });
    expect(screen.getByLabelText("Cliente")).toBeDisabled();
    expect(within(panel).getAllByRole("heading")).toHaveLength(1);
    expect(
      within(panel).getByRole("heading", { name: "Importar documentos" }),
    ).toBeVisible();
    expect(
      within(panel).getByText(/Cliente selecionado: Cliente A/),
    ).toBeVisible();
    expect(
      within(panel).getByText(/Os arquivos serão associados a este cliente/),
    ).toBeVisible();
    expect(
      within(panel).queryByRole("link", { name: /nota fiscal/i }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Notas fiscais" })).toHaveAttribute(
      "href",
      "/documents?client=client_a&type=invoices&view=files",
    );
    expect(
      screen.getAllByRole("button", { name: "Importar documentos" }),
    ).toHaveLength(1);
    fireEvent.click(
      within(panel).getByRole("button", { name: "Fechar importação" }),
    );
    expect(
      screen.queryByRole("region", { name: "Importação de documentos" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Importar documentos" }),
    ).toBeVisible();
    expect(screen.getByLabelText("Cliente")).toBeEnabled();
  });
  it("filtra no servidor e retorna da revisão ao cliente e tipo selecionados", async () => {
    const props = services();
    render(
      <DocumentsPage
        {...props}
        clientId="client_a"
        category="statements"
        financialCenterVisible
      />,
    );
    expect(
      await screen.findByRole("link", { name: "Revisar importação" }),
    ).toHaveAttribute(
      "href",
      "/review/batch_a/job_a?return_to=%2Fdocuments%3Fclient%3Dclient_a%26type%3Dstatements%26view%3Dfiles",
    );
    expect(props.service.list).toHaveBeenCalledWith(
      "category=statements&client_id=client_a",
      expect.any(AbortSignal),
    );
    expect(
      screen.getByRole("link", { name: "Central Financeira" }),
    ).toHaveAttribute("href", "/financial/client_a");
    fireEvent.change(screen.getByLabelText("Cliente"), {
      target: { value: "unassigned" },
    });
    expect(push).toHaveBeenCalledWith(
      "/documents?client=unassigned&type=statements",
    );
  });
  it("exige confirmação e preserva a versão ao associar arquivos do envio", async () => {
    const props = services();
    render(<DocumentsPage {...props} clientId="client_a" batchId="batch_a" />);
    const link = await screen.findByRole("link", {
      name: "Revisar importa\u00e7\u00e3o",
    });
    expect(link).toHaveAttribute(
      "href",
      "/review/batch_a/job_a?return_to=%2Fdocuments%3Fclient%3Dclient_a%26batch%3Dbatch_a%26view%3Dfiles",
    );
    expect(receivedService.confirm).not.toHaveBeenCalled();
    expect(props.organization.organize).not.toHaveBeenCalled();
  });
  it("não exibe um documento expirado nem oferece associação ou revisão", async () => {
    const props = services([
      {
        ...file,
        expires_at: "2020-01-01T00:00:00Z",
        context: { ...file.context, client_id: "client_other" },
      },
    ]);
    render(<DocumentsPage {...props} clientId="client_a" batchId="batch_a" />);
    await screen.findByText(/Nenhum documento encontrado/);
    expect(screen.queryByText(file.filename)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Confirmar associação ao cliente" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Revisar importação" }),
    ).not.toBeInTheDocument();
    expect(props.organization.organize).not.toHaveBeenCalled();
    expect(receivedService.confirm).not.toHaveBeenCalled();
  });
  it("aguarda a leitura antes de oferecer a confirmação do titular", async () => {
    const props = services([{ ...file, status: "running" }]);
    render(<DocumentsPage {...props} clientId="client_a" batchId="batch_a" />);
    await screen.findByText("Processando");
    expect(
      screen.queryByRole("button", { name: "Confirmar associação ao cliente" }),
    ).not.toBeInTheDocument();
    expect(receivedService.confirm).not.toHaveBeenCalled();
  });
  it("mantém a próxima página quando a página filtrada está vazia", async () => {
    const props = services([]);
    vi.mocked(props.service.list).mockResolvedValue({
      items: [],
      next_cursor: "next",
    });
    render(<DocumentsPage {...props} category="receipts" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Próxima página" }),
    );
    await waitFor(() =>
      expect(props.service.list).toHaveBeenLastCalledWith(
        "category=receipts&cursor=next",
        expect.any(AbortSignal),
      ),
    );
  });
});
