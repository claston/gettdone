import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import JSZip from "jszip";
import { jsPDF } from "jspdf";
import { originalRows, examples } from "../src/integrated/model";
const key = "ofx-ux-lab-e2-v1";
async function stored(page: Page) {
  return page.evaluate((key) => JSON.parse(localStorage.getItem(key)!), key);
}
async function nav(page: Page, label: string, mobile: boolean) {
  if (mobile)
    await page.getByRole("button", { name: "Menu E.2", exact: true }).click();
  await page
    .getByRole("navigation", { name: "Navegação E.2" })
    .getByRole("button", { name: label, exact: true })
    .click();
}
async function office(page: Page, mobile: boolean) {
  if (mobile)
    await page.getByRole("button", { name: "Menu E.2", exact: true }).click();
  await page.locator(".e2-scope-switch").click();
}
async function addExamples(
  page: Page,
  ids?: string[],
  mode: "converter" | "documents" = "converter",
) {
  await page
    .getByRole("button", {
      name: mode === "converter" ? "Enviar arquivos" : "Enviar documentos",
      exact: true,
    })
    .click();
  if (ids) {
    await page
      .getByRole("button", { name: "Desmarcar todos", exact: true })
      .click();
    for (const id of ids) {
      const name = examples.find((f) => f.id === id)!.name;
      await page
        .locator(".e2-example-list label")
        .filter({ hasText: name })
        .getByRole("checkbox")
        .check();
    }
  }
  await page.getByRole("button", { name: /^Adicionar \d+ arquivo/ }).click();
}
async function client(page: Page, name: string) {
  await page
    .locator(".e2-client-table tr")
    .filter({ hasText: name })
    .getByRole("button", { name: "Financeiro", exact: true })
    .click();
}
async function converter(page: Page, mobile: boolean) {
  await page.goto("/e2");
  await nav(page, "Conversor", mobile);
}
async function importReady(page: Page, count = 1) {
  await page
    .getByRole("dialog", { name: "Importar no Financeiro", exact: true })
    .getByRole("button", {
      name: `Importar ${count} ${count === 1 ? "extrato" : "extratos"}`,
      exact: true,
    })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Importação concluída", exact: true }),
  ).toBeVisible();
}

test("E2: conversão independente de vários arquivos baixa formatos sem alterar o Financeiro", async ({
  page,
  isMobile,
}) => {
  await converter(page, isMobile);
  const before = await stored(page);
  await addExamples(page);
  await expect(page.locator(".e2-conversion-table tbody tr")).toHaveCount(8);
  for (const [label, ext] of [
    ["CSV em ZIP", "csv"],
    ["Excel (.xlsx) em ZIP", "xlsx"],
    ["OFX em ZIP", "ofx"],
  ]) {
    await page.getByText("Baixar conversões", { exact: true }).click();
    const waiting = page.waitForEvent("download");
    await page.getByRole("button", { name: label, exact: true }).click();
    const file = await waiting;
    const zip = await JSZip.loadAsync(await readFile((await file.path())!));
    expect(
      Object.keys(zip.files).filter((n) => n.endsWith(`.${ext}`)),
    ).toHaveLength(5);
    await page.getByText("Baixar conversões", { exact: true }).click();
  }
  await page
    .getByRole("button", { name: "Finalizar conversão", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText("Conversão finalizada");
  const after = await stored(page);
  expect(after.imported).toEqual(before.imported);
  expect(after.accounts).toEqual(before.accounts);
  expect(after.documentIds).toEqual(before.documentIds);
});

test("E2: correção revisada é importada e mantém o original e o histórico", async ({
  page,
  isMobile,
}) => {
  await converter(page, isMobile);
  await addExamples(page, ["flora-correcao"]);
  await page
    .getByRole("button", { name: "Revisar resultado", exact: true })
    .click();
  const row = originalRows.find(
    (r) => r.sourceId === "flora-2_2026-11-01_2026-11-30",
  )!;
  await expect(
    page.getByRole("dialog", { name: "Revisão de extratos" }),
  ).toContainText("Diferença de R$ 50,00");
  await expect(
    page.getByRole("button", { name: "Confirmar revisão", exact: true }),
  ).toBeDisabled();
  await page
    .getByLabel("Valor da linha 1", { exact: true })
    .fill((row.originalAmount / 100).toFixed(2).replace(".", ","));
  await page.getByLabel("Valor da linha 1", { exact: true }).press("Tab");
  await expect(page.locator(".e2-check")).toContainText(
    "correspondem ao saldo final",
  );
  if (isMobile)
    await page.getByRole("button", { name: "Original", exact: true }).click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  const download = page.waitForEvent("download");
  await page
    .locator(".e2-original>header")
    .getByRole("button", { name: "Baixar original", exact: true })
    .click();
  const bytes = await readFile((await (await download).path())!);
  expect(bytes.subarray(0, 4).toString()).toBe("%PDF");
  await page
    .getByRole("button", { name: "Confirmar revisão", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await importReady(page);
  await expect(
    page.getByRole("dialog", { name: "Importação concluída" }),
  ).toContainText("37 movimentações incorporadas");
  await page
    .getByRole("button", { name: "Ver movimentações", exact: true })
    .click();
  await expect(page.getByLabel("Empresa ativa")).toHaveValue("flora");
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("37");
  const s = await stored(page);
  expect(
    s.history.some(
      (h: { movementId: string; action: string }) =>
        h.movementId === row.id && h.action.includes("antes da importação"),
    ),
  ).toBe(true);
  expect(s.documentIds).toContain("flora-correcao");
  await page.reload();
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("37");
});

test("E2: importação iniciada no Financeiro preserva empresa, conta, período e busca", async ({
  page,
}) => {
  await page.goto("/e2");
  await client(page, "Estúdio Forma");
  await page
    .getByRole("button", { name: "Movimentações", exact: true })
    .click();
  await page.getByLabel("Período financeiro").selectOption("aug");
  await page.getByLabel("Pesquisar movimentações").fill("PIX");
  const before = await stored(page);
  await page
    .getByRole("button", { name: "Importar extratos", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Desmarcar todos", exact: true })
    .click();
  await page
    .locator(".e2-example-list label")
    .filter({ hasText: "forma_vertice_agosto_16-31.ofx" })
    .getByRole("checkbox")
    .check();
  await page
    .getByRole("button", { name: "Adicionar 1 arquivo", exact: true })
    .click();
  await expect(page.locator(".e2-return-context")).toContainText(
    "Estúdio Forma",
  );
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await importReady(page);
  await page
    .getByRole("button", { name: "Voltar ao Financeiro", exact: true })
    .click();
  await expect(page.getByLabel("Pesquisar movimentações")).toHaveValue("PIX");
  await expect(page.getByLabel("Período financeiro")).toHaveValue("aug");
  await expect(page.locator(".e2-coverage-warning")).toHaveCount(0);
  const after = await stored(page);
  expect(after.context).toEqual(before.context);
  expect(after.table).toEqual(before.table);
  expect(after.imported.length).toBe(before.imported.length + 1);
});

test("E2: extrato repetido não duplica nem sobrescreve dados confirmados", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e2");
  await client(page, "Café Aurora");
  await page
    .getByRole("button", { name: "Movimentações", exact: true })
    .click();
  await page.getByLabel("Período financeiro").selectOption("nov");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await page
    .getByTestId("finance-row-aurora-1-2026-11-7")
    .locator(".ef-description-link")
    .click();
  await page
    .getByRole("button", { name: "Editar informações", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "Pagador / recebedor", exact: true })
    .fill("Papelaria revisada");
  await page
    .getByRole("button", { name: "Salvar informações", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Fechar detalhe", exact: true })
    .click();
  const before = await stored(page);
  await office(page, isMobile);
  await nav(page, "Conversor", isMobile);
  await addExamples(page, ["aurora-repetido"]);
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await expect(page.getByTestId("import-aurora-repetido")).toContainText(
    "Já importado",
  );
  await expect(page.locator(".e2-import-summary")).toContainText(
    "0 extratos prontos",
  );
  const after = await stored(page);
  expect(after.edits).toEqual(before.edits);
  expect(after.imported).toEqual(before.imported);
});

test("E2: conta não identificada pode ser cadastrada na prévia sem converter novamente", async ({
  page,
  isMobile,
}) => {
  await converter(page, isMobile);
  await addExamples(page, ["aurora-conta"]);
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await expect(page.getByTestId("import-aurora-conta")).toContainText(
    "Selecione ou adicione",
  );
  await page
    .getByRole("button", { name: "Adicionar conta", exact: true })
    .click();
  await page.getByLabel("Banco", { exact: true }).fill("Banco Lago");
  await page.getByLabel("Número da conta", { exact: true }).fill("9077-2");
  await page
    .getByRole("button", { name: "Adicionar e selecionar", exact: true })
    .click();
  await importReady(page);
  await page
    .getByRole("button", { name: "Ver movimentações", exact: true })
    .click();
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("8");
  await expect(page.locator(".e2-account-filter summary")).toContainText(
    "Banco Lago",
  );
  expect((await stored(page)).accounts).toHaveLength(7);
  await page.getByLabel("Pesquisar movimentações").fill("Mercado");
  await page.locator(".ef-export-popover summary").click();
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "CSV (.csv)", exact: true }).click();
  expect(
    (await readFile((await (await waiting).path())!)).toString("utf8"),
  ).toContain("Banco Lago");
});

test("E2: documentos recebidos podem ser preparados pelo mesmo revisor e consultados no Financeiro", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e2");
  await nav(page, "Documentos", isMobile);
  await addExamples(
    page,
    ["forma-complemento", "nota-flora", "comprovante-forma", "contrato-forma"],
    "documents",
  );
  expect((await stored(page)).imported).toHaveLength(35);
  await page
    .getByTestId("document-forma-complemento")
    .getByRole("button", { name: "Preparar extrato", exact: true })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Revisão de extratos" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await importReady(page);
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page
    .getByTestId("document-forma-complemento")
    .getByRole("button", { name: "Ver movimentações", exact: true })
    .click();
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("18");
  const s = await stored(page);
  expect(
    s.documentIds.filter((id: string) => id === "forma-complemento"),
  ).toHaveLength(1);
  expect(s.preparations["nota-flora"]).toBeUndefined();
});

test("E2: identificação de documentos de apoio preserva o original e não cria movimentos", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e2");
  await nav(page, "Documentos", isMobile);
  await addExamples(page, ["contrato-forma"], "documents");
  await page
    .getByTestId("document-contrato-forma")
    .locator(".e2-file-name")
    .click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("dialog", { name: "Documento original" })
    .locator("footer")
    .getByRole("button", { name: "Baixar original", exact: true })
    .click();
  const before = await readFile((await (await waiting).path())!);
  await page
    .getByLabel("Identificar empresa do documento")
    .selectOption("forma");
  await page.getByLabel("Identificar mês do documento").fill("2026-11");
  await page
    .getByRole("button", { name: "Fechar documento", exact: true })
    .click();
  await page.reload();
  await page.getByLabel("Pesquisar documentos").fill("contrato");
  await expect(page.getByTestId("document-contrato-forma")).toContainText(
    "Estúdio Forma",
  );
  await page
    .getByTestId("document-contrato-forma")
    .locator(".e2-file-name")
    .click();
  const afterWaiting = page.waitForEvent("download");
  await page
    .getByRole("dialog", { name: "Documento original" })
    .locator("footer")
    .getByRole("button", { name: "Baixar original", exact: true })
    .click();
  expect(await readFile((await (await afterWaiting).path())!)).toEqual(before);
  expect((await stored(page)).imported).toHaveLength(35);
});

test("E2: upload múltiplo guarda PDFs originais, deduplica conteúdo e não inventa extração", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e2");
  await nav(page, "Documentos", isMobile);
  const pdf = new jsPDF();
  pdf.text("Documento enviado para o experimento E.2", 15, 20);
  const buffer = Buffer.from(pdf.output("arraybuffer"));
  await page
    .getByRole("button", { name: "Enviar documentos", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Arquivos do computador", exact: true })
    .click();
  await page.getByLabel("Selecionar arquivos do computador").setInputFiles([
    { name: "meu-original.pdf", mimeType: "application/pdf", buffer },
    { name: "copia-renomeada.pdf", mimeType: "application/pdf", buffer },
  ]);
  await expect(page.getByRole("status")).toContainText(
    "1 arquivo já estava disponível",
  );
  await page.getByLabel("Pesquisar documentos").fill("meu-original");
  await page.locator(".e2-documents-table .e2-file-name").click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  await expect(
    page.getByRole("dialog", { name: "Documento original" }),
  ).toContainText("extração deste laboratório");
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("dialog", { name: "Documento original" })
    .locator("footer")
    .getByRole("button", { name: "Baixar original", exact: true })
    .click();
  expect(await readFile((await (await waiting).path())!)).toEqual(buffer);
  expect((await stored(page)).imported).toHaveLength(35);
});

test("E2: resumo sem gráfico detalha totais e mantém intervalos personalizados e agrupamentos", async ({
  page,
}) => {
  await page.goto("/e2");
  await client(page, "Café Aurora");
  await expect(page.locator(".ef-chart-bars")).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: /jun/ })).toBeVisible();
  const amount = await page
    .getByRole("button", { name: /^Saídas agosto de 2026:/ })
    .textContent();
  await page.getByRole("button", { name: /^Saídas agosto de 2026:/ }).click();
  await expect(page.getByTestId("filtered-outflow")).toHaveText(amount!);
  await page.getByLabel("Agrupar movimentações").selectOption("category");
  await expect(page.locator(".ef-group-row")).not.toHaveCount(0);
  await page
    .getByRole("button", { name: "Voltar ao Financeiro", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Alterar datas", exact: true })
    .click();
  await page.getByLabel("Data inicial", { exact: true }).fill("2026-08-10");
  await page.getByLabel("Data final", { exact: true }).fill("2026-09-15");
  await page
    .getByRole("button", { name: "Aplicar período", exact: true })
    .click();
  expect((await stored(page)).context.from).toBe("2026-08-10");
  await page
    .getByRole("button", { name: "Movimentações", exact: true })
    .click();
  await page.getByLabel("Agrupar movimentações").selectOption("account");
  await expect(page.locator(".ef-group-row")).toHaveCount(2);
});

test("E2: rastreabilidade entre movimentação, original e documentos de apoio", async ({
  page,
}) => {
  await page.goto("/e2");
  await client(page, "Café Aurora");
  await page
    .getByRole("button", { name: "Movimentações", exact: true })
    .click();
  await page.getByLabel("Período financeiro").selectOption("nov");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await page
    .getByTestId("finance-row-aurora-1-2026-11-7")
    .locator(".ef-description-link")
    .click();
  await expect(page.locator(".e2-related button")).toHaveCount(2);
  await page
    .locator(".e2-related")
    .getByRole("button", { name: "aurora_nota_0418.pdf" })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Documento original" }),
  ).toContainText("Não gera movimentações financeiras");
  await page
    .getByRole("button", { name: "Fechar documento", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Extrato original", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  await page
    .getByRole("button", {
      name: "Ver movimentações no Financeiro",
      exact: true,
    })
    .click();
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("37");
  await expect(page.locator(".e2-source-filter")).toContainText("aurora");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("E2: carteira permite adicionar e editar cliente, sem obrigar o conversor a usá-lo", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e2");
  await page
    .getByRole("button", { name: "Adicionar cliente", exact: true })
    .click();
  await page.getByLabel("Nome da empresa", { exact: true }).fill("Oficina Ipê");
  await page
    .getByLabel("Atividade (opcional)", { exact: true })
    .fill("Manutenção");
  await page
    .getByRole("button", { name: "Salvar cliente", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Editar Oficina Ipê", exact: true })
    .click();
  await page
    .getByLabel("Nome da empresa", { exact: true })
    .fill("Oficina Ipê Ltda.");
  await page
    .getByRole("button", { name: "Salvar cliente", exact: true })
    .click();
  await expect(page.locator(".e2-client-table")).toContainText(
    "Oficina Ipê Ltda.",
  );
  await nav(page, "Conversor", isMobile);
  await addExamples(page, ["aurora-maio"]);
  await expect(page.getByTestId("conversion-aurora-maio")).toContainText(
    "Café Aurora",
  );
  expect((await stored(page)).imported).toHaveLength(35);
});

test("E2: retomada e reset preservam a referência E.1, sem chamadas externas", async ({
  page,
  isMobile,
}) => {
  const external: string[] = [],
    errors: string[] = [];
  page.on("request", (r) => {
    if (
      /^https?:/.test(r.url()) &&
      !r.url().startsWith("http://127.0.0.1:4175/")
    )
      external.push(r.url());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/e1/a");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  const previous = await page.evaluate(() =>
    localStorage.getItem("ofx-ux-lab-e1-v1"),
  );
  await converter(page, isMobile);
  await addExamples(page, ["forma-complemento"]);
  await page
    .getByRole("button", { name: "Revisar resultado", exact: true })
    .click();
  const description = page.getByLabel("Descrição da linha 1", { exact: true });
  const originalDescription = await description.inputValue();
  await description.fill("");
  await description.press("Tab");
  await expect(description).toHaveValue(originalDescription);
  await page
    .getByLabel("Descrição da linha 1", { exact: true })
    .fill("Descrição revisada E.2");
  await page.getByLabel("Descrição da linha 1", { exact: true }).press("Tab");
  await page.reload();
  await expect(
    page.getByRole("dialog", { name: "Revisão de extratos" }),
  ).toBeVisible();
  await expect(
    page.getByLabel("Descrição da linha 1", { exact: true }),
  ).toHaveValue("Descrição revisada E.2");
  await page
    .getByRole("button", { name: "Fechar janela", exact: true })
    .click();
  if (isMobile)
    await page.getByRole("button", { name: "Menu E.2", exact: true }).click();
  await page
    .getByRole("button", { name: "Reiniciar E.2", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Reiniciar dados de E.2", exact: true })
    .click();
  expect((await stored(page)).conversionIds).toHaveLength(0);
  expect(
    await page.evaluate(() => localStorage.getItem("ofx-ux-lab-e1-v1")),
  ).toBe(previous);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  if (!isMobile)
    await expect(page.getByRole("button", { name: "Menu E.2" })).toBeHidden();
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

test("E2: capturas das jornadas integradas", async ({
  page,
  isMobile,
}, info) => {
  const capture = async (name: string, fullPage = false) => {
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: `docs/screenshots/${info.project.name}-e2-${name}.png`,
      fullPage,
      scale: "css",
    });
  };
  await page.goto("/e2");
  await capture("clientes", true);
  await client(page, "Café Aurora");
  await capture("financeiro", true);
  await page
    .getByRole("button", { name: "Movimentações", exact: true })
    .click();
  await capture("movimentacoes", true);
  await office(page, isMobile);
  await nav(page, "Conversor", isMobile);
  await addExamples(page);
  await capture("conversor", true);
  await page
    .getByTestId("conversion-flora-correcao")
    .getByRole("button", { name: "Revisar resultado", exact: true })
    .click();
  if (!isMobile)
    await expect(
      page.getByRole("region", { name: "Documento original" }),
    ).toHaveAttribute("data-ready", "true");
  await capture("revisao");
  if (isMobile) {
    await page.getByRole("button", { name: "Original", exact: true }).click();
    await expect(
      page.getByRole("region", { name: "Documento original" }),
    ).toHaveAttribute("data-ready", "true");
    await capture("original");
  }
  await page
    .getByRole("button", { name: "Fechar janela", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Importar no Financeiro", exact: true })
    .click();
  await capture("previa");
  await importReady(page, 2);
  await capture("resultado");
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await nav(page, "Documentos", isMobile);
  await page
    .getByLabel("Tipo de documento", { exact: true })
    .selectOption("invoice");
  await capture("documentos", true);
});
