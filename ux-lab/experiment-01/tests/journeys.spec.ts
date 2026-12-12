import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import JSZip from "jszip";

test("A: corrigir diferença, confirmar, avançar e retomar", async ({
  page,
}) => {
  await page.goto("/a");
  await page
    .getByRole("button", {
      name: "Abrir tarefa: cafe-aurora_extrato_2026-11.pdf",
      exact: true,
    })
    .click();
  await expect(page.getByText("Diferença de R$ 125,00")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Confirmar e próximo" }),
  ).toBeDisabled();
  await page.getByLabel("Valor do lançamento 3").fill("-485.90");
  await expect(page.getByText("Diferença de R$ 125,00")).toHaveCount(0);
  await page.reload();
  await expect(page.getByLabel("Valor do lançamento 3")).toHaveValue("-485.90");
  await page.getByRole("button", { name: "Confirmar e próximo" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "Documento conferido" }),
  ).toBeVisible();
});

test("B: localizar por cliente e mês, prévia e exportação real dos três formatos", async ({
  page,
  isMobile,
}) => {
  await page.goto("/b");
  await page.getByRole("button", { name: "Abrir pasta Café Aurora" }).click();
  await page.getByLabel("Filtrar mês").selectOption("2026-10");
  await expect(
    page.getByRole("button", {
      name: "Abrir documento: cafe-aurora_extrato_2026-10.pdf",
      exact: true,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", {
      name: "Abrir documento: cafe-aurora_extrato_2026-10.pdf",
      exact: true,
    })
    .click();
  if (isMobile) await page.getByRole("tab", { name: "PDF original" }).click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toBeVisible();
  await expect(page.locator("canvas")).toBeVisible();
  await page.getByRole("button", { name: "Fechar revisão" }).click();
  await page
    .getByLabel("Selecionar cafe-aurora_extrato_2026-10.pdf", { exact: true })
    .check();
  await page.getByRole("button", { name: /Preparar exportação/ }).click();
  for (const [format, extension] of [
    ["OFX", "ofx"],
    ["Excel", "xlsx"],
    ["ZIP", "zip"],
  ]) {
    await page.getByRole("radio", { name: new RegExp(`^${format}`) }).check();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Baixar arquivos" }).click();
    const file = await download;
    expect(file.suggestedFilename()).toMatch(new RegExp(`\\.${extension}$`));
    const bytes = await readFile((await file.path())!);
    if (extension === "ofx") {
      expect(bytes.toString("utf8")).toContain("<TRNAMT>-485.90</TRNAMT>");
      expect(bytes.toString("utf8")).toContain("<ACCTID>1086-1</ACCTID>");
    } else {
      const archive = await JSZip.loadAsync(bytes);
      if (extension === "xlsx")
        expect(
          await archive.file("xl/worksheets/sheet2.xml")!.async("string"),
        ).toContain("-485.9");
      else {
        const original = Object.values(archive.files).find((entry) =>
          entry.name.endsWith(".pdf"),
        )!;
        expect(original.name).toContain("Café Aurora/2026-10/1086-1/");
        expect((await original.async("string")).startsWith("%PDF-")).toBe(true);
      }
    }
  }
});

test("C: manter cliente e competência, revisar e preparar apenas documentos disponíveis", async ({
  page,
}) => {
  await page.goto("/c");
  await page.getByRole("button", { name: "Trabalhar com Café Aurora" }).click();
  await expect(
    page.getByRole("heading", { name: "Café Aurora", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText("A conferência se refere aos documentos recebidos."),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Conferir documentos", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Conferência de novembro", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Fechar revisão" }).click();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Café Aurora", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Preparar pasta/ }).click();
  await expect(
    page.getByRole("dialog", { name: "Preparar exportação" }),
  ).toBeVisible();
  await expect(page.getByText(/ficarão de fora/)).toBeVisible();
});

for (const route of ["a", "b", "c"]) {
  test(`${route.toUpperCase()}: envio múltiplo, identificação e dados compartilhados`, async ({
    page,
  }) => {
    await page.goto(`/${route}`);
    await page
      .getByRole("button", { name: "Enviar documentos", exact: true })
      .first()
      .click();
    await page
      .getByRole("button", { name: "Usar 3 documentos de exemplo" })
      .click();
    await expect(page.getByText("3 documentos adicionados")).toBeVisible();
    await expect(
      page.getByText("1 documento precisa de identificação."),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Identificar documento", exact: true })
      .click();
    await page.getByLabel("Cliente do documento").selectOption("c1");
    await page.getByLabel("Mês do documento").selectOption("2026-11");
    await page.getByLabel("Tipo do documento").selectOption("receipt");
    await page.getByRole("button", { name: "Confirmar e próximo" }).click();
    await page.goto("/");
    await expect(
      page.getByText("57 documentos", { exact: true }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Reiniciar dados" }).click();
    await page
      .getByRole("button", { name: "Sim, reiniciar experimento" })
      .click();
    await expect(
      page.getByText("54 documentos", { exact: true }),
    ).toBeVisible();
  });
}

test("envio por seletor aceita vários PDFs e mantém originais ao recarregar", async ({
  page,
  isMobile,
}) => {
  await page.goto("/b");
  await page
    .getByRole("button", { name: "Enviar documentos", exact: true })
    .click();
  await page.getByLabel("Escolher PDFs").setInputFiles([
    {
      name: "cafe-aurora_comprovante_2026-11.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4\n%%EOF"),
    },
    {
      name: "sem-identificacao.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4\n%%EOF"),
    },
  ]);
  await expect(page.getByText("2 documentos adicionados")).toBeVisible();
  await page
    .getByRole("button", { name: "Identificar documento", exact: true })
    .click();
  await page.reload();
  await expect(page.getByLabel("Cliente do documento")).toHaveValue("");
  if (isMobile) await page.getByRole("tab", { name: "PDF original" }).click();
  await expect(
    page.getByText("Não foi possível exibir este PDF."),
  ).toBeVisible();
});

test("navegação de teclado e ausência de rolagem horizontal na página", async ({
  page,
  isMobile,
}) => {
  await page.goto("/a");
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await expect(page.getByRole("button", { name: "Menu", exact: true }))[
    isMobile ? "toBeVisible" : "toBeHidden"
  ]();
  await page
    .getByRole("button", { name: "Enviar documentos", exact: true })
    .first()
    .click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("identificação incompleta bloqueia confirmação e a edição preserva o original", async ({
  page,
  isMobile,
}) => {
  await page.goto("/a");
  await page
    .getByRole("button", {
      name: "Abrir tarefa: cafe-aurora_extrato_2026-11.pdf",
      exact: true,
    })
    .click();
  await page.getByLabel("Valor do lançamento 3").fill("-485.90");
  await page.getByLabel("Mês do documento").selectOption("");
  await expect(
    page.getByRole("button", { name: "Confirmar e próximo" }),
  ).toBeDisabled();
  await page.getByLabel("Mês do documento").selectOption("2026-11");
  await page.getByLabel("Valor do lançamento 1").fill("");
  await page.reload();
  await expect(page.getByLabel("Valor do lançamento 1")).toHaveValue("");
  await expect(
    page.getByRole("button", { name: "Confirmar e próximo" }),
  ).toBeDisabled();
  await page.getByLabel("Valor do lançamento 1").fill("2840.00");
  if (isMobile) await page.getByRole("tab", { name: "PDF original" }).click();
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Baixar original", exact: true })
    .click();
  const original = await readFile((await (await waiting).path())!);
  const compactText = original.toString("latin1").replace(/\s/g, "");
  expect(compactText.includes("-485,90")).toBe(true);
  expect(compactText.includes("-360,90")).toBe(false);
});

test("seleção e filtros sobrevivem ao recarregamento sem chamadas externas", async ({
  page,
}) => {
  const external: string[] = [];
  page.on("request", (request) => {
    if (
      /^https?:/.test(request.url()) &&
      !request.url().startsWith("http://127.0.0.1:4175/")
    )
      external.push(request.url());
  });
  await page.goto("/b");
  await page.getByRole("button", { name: "Abrir pasta Café Aurora" }).click();
  await page.getByLabel("Filtrar mês").selectOption("2026-10");
  await page
    .getByLabel("Selecionar cafe-aurora_extrato_2026-10.pdf", { exact: true })
    .check();
  await page.reload();
  await expect(page.getByLabel("Filtrar mês")).toHaveValue("2026-10");
  await expect(
    page.getByLabel("Selecionar cafe-aurora_extrato_2026-10.pdf", {
      exact: true,
    }),
  ).toBeChecked();
  expect(external).toEqual([]);
});
