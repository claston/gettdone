import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import JSZip from "jszip";
const key = "ofx-ux-lab-e1-v1";
const paper = "aurora-1-2026-11-7";
async function nav(page: Page, label: string, mobile: boolean) {
  if (mobile)
    await page
      .getByRole("button", { name: "Menu financeiro", exact: true })
      .click();
  await page
    .getByRole("navigation", { name: "Navegação financeira" })
    .getByRole("button", { name: label, exact: true })
    .click();
}
async function period(page: Page, from: string, to: string) {
  await page.getByLabel("Data inicial", { exact: true }).fill(from);
  await page.getByLabel("Data final", { exact: true }).fill(to);
  await page
    .getByRole("button", { name: "Aplicar período", exact: true })
    .click();
}
async function openPaper(page: Page) {
  await page.getByLabel("Atalho de período").selectOption("nov");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await page
    .getByTestId(`finance-row-${paper}`)
    .locator(".ef-description-link")
    .click();
}

test("E1-A: busca, ordenação, agrupamentos e filtros calculam apenas o recorte", async ({
  page,
}) => {
  await page.goto("/e1/a");
  await page.getByLabel("Atalho de período").selectOption("nov");
  for (const query of ["Papelaria", "1250,00", "06/11/2026"]) {
    await page.getByLabel("Pesquisar movimentações").fill(query);
    await expect(page.getByTestId(`finance-row-${paper}`)).toBeVisible();
  }
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await expect(page.getByTestId("filtered-outflow")).toHaveText("R$ 1.250,00");
  await expect(page.getByTestId("filtered-inflow")).toHaveText("R$ 0,00");
  await page.getByLabel("Agrupar movimentações").selectOption("category");
  await page.locator(".ef-group-row button").click();
  await expect(page.getByTestId(`finance-row-${paper}`)).toBeVisible();
  await page.getByLabel("Selecionar todos os resultados").check();
  await expect(page.locator(".ef-selection")).toContainText("1 selecionada");
  await page
    .getByRole("button", { name: "Limpar seleção", exact: true })
    .click();
  await page.getByLabel("Agrupar movimentações").selectOption("none");
  await page
    .getByRole("button", { name: "Limpar filtros", exact: true })
    .click();
  await page.getByRole("button", { name: "Data", exact: true }).click();
  await expect(
    page.locator('.ef-movement-table th[aria-sort="ascending"]'),
  ).toHaveText("Data");
  await page.getByRole("button", { name: "Filtros", exact: true }).click();
  await page.getByLabel("Filtrar categoria").selectOption("Fornecedores");
  await page.getByLabel("Valor mínimo", { exact: true }).fill("1200,00");
  await page.getByLabel("Valor máximo", { exact: true }).fill("1300,00");
  await expect(page.getByTestId(`finance-row-${paper}`)).toBeVisible();
  await page.getByLabel("Valor mínimo", { exact: true }).fill("9999,00");
  await expect(page.getByRole("alert")).toContainText("Revise os limites");
  await expect(
    page.getByText("Nenhuma movimentação neste recorte"),
  ).toBeVisible();
});

test("E1-A: exportação usa todas as páginas filtradas e seleção explícita", async ({
  page,
}) => {
  await page.goto("/e1/a");
  await page.getByLabel("Tipo de movimentação").selectOption("out");
  await page.getByLabel("Linhas por página").selectOption("25");
  const count = Number(
    await page.locator(".ef-table-subtools>span>strong").textContent(),
  );
  expect(count).toBeGreaterThan(25);
  await page.locator(".ef-export-popover summary").click();
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "CSV (.csv)", exact: true }).click();
  const csv = (await readFile((await (await waiting).path())!)).toString(
    "utf8",
  );
  expect(csv.trim().split("\r\n")).toHaveLength(count + 1);
  const download = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Excel (.xlsx)", exact: true })
    .click();
  const workbook = await JSZip.loadAsync(
    await readFile((await (await download).path())!),
  );
  const xml = await workbook.file("xl/worksheets/sheet1.xml")!.async("string");
  expect((xml.match(/<row /g) ?? []).length).toBe(count + 1);
  expect(await workbook.file("xl/workbook.xml")!.async("string")).toContain(
    "Cobertura",
  );
  await page.locator(".ef-export-popover summary").click();
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await page
    .getByLabel(`Selecionar movimentação ${paper}`, { exact: true })
    .check();
  await page.locator(".ef-export-popover summary").click();
  const selected = page.waitForEvent("download");
  await page.getByRole("button", { name: "CSV (.csv)", exact: true }).click();
  const data = (await readFile((await (await selected).path())!)).toString(
    "utf8",
  );
  expect(data.trim().split("\r\n")).toHaveLength(2);
  expect(data).toContain("1250,00");
});

test("E1-A: colunas, teclado, categoria e alterações compartilhadas com E1-B", async ({
  page,
  isMobile,
}) => {
  await page.goto("/e1/a");
  await page.getByLabel("Atalho de período").selectOption("nov");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await page
    .locator(".ef-popover")
    .filter({ has: page.locator("summary").filter({ hasText: "Colunas" }) })
    .locator("summary")
    .click();
  await page.getByLabel("Saldo no extrato", { exact: true }).check();
  await expect(
    page.getByRole("columnheader", { name: "Saldo no extrato", exact: true }),
  ).toBeVisible();
  const row = page.getByTestId(`finance-row-${paper}`);
  await row.focus();
  await page.keyboard.press("Space");
  await expect(row.locator("input[type=checkbox]")).toBeChecked();
  await page.getByLabel("Aplicar categoria à seleção").selectOption("Serviços");
  await page.keyboard.press("Escape");
  await page.goto("/e1/b");
  await expect(page.getByLabel("Atalho de período")).toHaveValue("nov");
  await nav(page, "Movimentações", isMobile);
  await expect(page.getByTestId(`finance-row-${paper}`)).toContainText(
    "Serviços",
  );
  await page.reload();
  await expect(page.getByLabel("Pesquisar movimentações")).toHaveValue(
    "Papelaria",
  );
});

test("E1-A: valor corrigido atualiza totais, preserva PDF e saldo bancário e pode ser desfeito", async ({
  page,
}) => {
  await page.goto("/e1/a");
  await openPaper(page);
  await page
    .getByRole("button", { name: "Editar informações", exact: true })
    .click();
  await page.getByText("Corrigir valor extraído", { exact: true }).click();
  await page.getByLabel("Valor corrigido da movimentação").fill("-1200,00");
  await page
    .getByLabel("Observação da movimentação")
    .fill("Comparação com o original feita para o experimento.");
  await page
    .getByRole("button", { name: "Salvar alterações", exact: true })
    .click();
  await expect(
    page.getByText("Valor alterado para consulta", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Extrato original", exact: true })
    .click();
  await expect(page.locator(".ef-original-excerpt")).toContainText(
    "-R$ 1.250,00",
  );
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Baixar extrato original", exact: true })
    .click();
  expect(
    (await readFile((await (await waiting).path())!))
      .toString("latin1")
      .replace(/\s/g, ""),
  ).toContain("-1.250,00");
  await page
    .getByRole("button", { name: "Fechar detalhe", exact: true })
    .click();
  await expect(page.getByTestId("filtered-outflow")).toHaveText("R$ 1.200,00");
  await expect(
    page.getByText("Valores corrigidos na consulta.", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await page
    .getByTestId(`finance-row-${paper}`)
    .locator(".ef-description-link")
    .click();
  await page.getByRole("button", { name: /^Histórico/ }).click();
  await page
    .getByRole("button", { name: "Desfazer última alteração", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Fechar detalhe", exact: true })
    .click();
  await expect(page.getByTestId("filtered-outflow")).toHaveText("R$ 1.250,00");
});

test("E1-A: período, múltiplas contas e saldos preservam o escopo da consulta", async ({
  page,
}) => {
  await page.goto("/e1/a");
  await page.getByLabel("Atalho de período").selectOption("nov");
  const before = await page
    .locator(".ef-summary .ef-amount-link")
    .allTextContents();
  await page.locator(".ef-account-filter summary").click();
  await page.getByLabel("Incluir Banco Vértice", { exact: true }).uncheck();
  await expect(
    page.getByLabel("Incluir Banco Jardim", { exact: true }),
  ).toBeDisabled();
  await page.locator(".ef-account-filter summary").click();
  await expect(page.locator(".ef-table-subtools>span>strong")).toHaveText("37");
  await page.getByLabel("Pesquisar movimentações").fill("Papelaria");
  await expect(page.locator(".ef-scope-note")).toContainText(
    "1 conta selecionada",
  );
  await page.getByLabel("Empresa", { exact: true }).selectOption("forma");
  await expect(page.getByLabel("Pesquisar movimentações")).toHaveValue("");
  await expect(page.locator(".ef-scope-note")).toContainText(
    "2 contas selecionadas",
  );
  await page.getByLabel("Data inicial", { exact: true }).fill("2026-11-30");
  await page.getByLabel("Data final", { exact: true }).fill("2026-06-01");
  await expect(
    page.getByRole("button", { name: "Aplicar período" }),
  ).toBeDisabled();
  await expect(page.getByRole("alert")).toContainText("período válido");
  await page.getByLabel("Empresa", { exact: true }).selectOption("aurora");
  await page.getByLabel("Atalho de período").selectOption("six");
  await page.getByLabel("Atalho de período").selectOption("nov");
  await expect(page.locator(".ef-summary .ef-amount-link")).toHaveText(before);
});

test("E1: lacuna explícita, importação complementar e repetida, reset independente", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  const previous = await page.evaluate(() =>
    localStorage.getItem("ofx-ux-lab-d-v1"),
  );
  await page.goto("/e1/a");
  await page.getByLabel("Empresa", { exact: true }).selectOption("forma");
  await period(page, "2026-08-01", "2026-08-31");
  await expect(
    page.getByText("Cobertura parcial nas contas selecionadas.", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.locator(".ef-summary>div").last()).toContainText(
    "Não disponível",
  );
  await page.getByRole("button", { name: "Ver períodos", exact: true }).click();
  await expect(page.locator(".ef-gap-list")).toContainText(
    "16/08/2026 a 31/08/2026",
  );
  await page
    .getByRole("button", {
      name: "Importar exemplos destes períodos",
      exact: true,
    })
    .click();
  await page
    .getByRole("button", { name: "Importar 1 extrato", exact: true })
    .click();
  await expect(
    page.getByText("Cobertura parcial nas contas selecionadas.", {
      exact: true,
    }),
  ).toHaveCount(0);
  const count = await page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key)!).imported.length,
    key,
  );
  await page
    .getByRole("button", { name: "Importar extratos", exact: true })
    .click();
  for (const check of await page
    .getByRole("dialog")
    .getByRole("checkbox")
    .all())
    await check.uncheck();
  await page
    .getByRole("checkbox", { name: /Importar forma_vertice_2026-08-16_31.ofx/ })
    .check();
  await page
    .getByRole("button", { name: "Importar 1 extrato", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText(
    "sem duplicar movimentações",
  );
  expect(
    await page.evaluate(
      (key) => JSON.parse(localStorage.getItem(key)!).imported.length,
      key,
    ),
  ).toBe(count);
  if (isMobile)
    await page.getByRole("button", { name: "Menu financeiro" }).click();
  await page
    .getByRole("button", { name: "Reiniciar E.1", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Reiniciar dados E.1", exact: true })
    .click();
  expect(
    await page.evaluate(() => localStorage.getItem("ofx-ux-lab-d-v1")),
  ).toBe(previous);
});

test("E1-B: do total aos registros e ao original, com contexto preservado", async ({
  page,
}) => {
  await page.goto("/e1/b");
  await page.getByLabel("Atalho de período").selectOption("nov");
  const amount = await page
    .getByRole("button", { name: /^Detalhar saídas:/ })
    .innerText();
  await page.getByRole("button", { name: /^Detalhar saídas:/ }).click();
  await expect(
    page.getByRole("dialog").getByTestId("filtered-outflow"),
  ).toHaveText(amount);
  await expect(
    page.getByRole("dialog").getByTestId("filtered-inflow"),
  ).toHaveText("R$ 0,00");
  await page
    .getByRole("dialog")
    .getByLabel("Pesquisar movimentações")
    .fill("Papelaria");
  await page
    .getByTestId(`finance-row-${paper}`)
    .locator(".ef-description-link")
    .click();
  await expect(
    page.getByRole("dialog", { name: "Detalhe da movimentação" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(1);
  await page.getByRole("button", { name: "Voltar ao financeiro" }).click();
  await expect(page.getByLabel("Atalho de período")).toHaveValue("nov");
  await expect(
    page.getByRole("button", { name: /^Detalhar saídas:/ }),
  ).toHaveText(amount);
});

test("E1-B: tabela mensal, categorias e gráfico abrem os mesmos valores", async ({
  page,
}) => {
  await page.goto("/e1/b");
  const monthly = page.getByRole("button", { name: /^Saídas agosto de 2026:/ });
  const total = await monthly.innerText();
  await monthly.click();
  await expect(
    page.getByRole("dialog").getByTestId("filtered-outflow"),
  ).toHaveText(total);
  await page.getByRole("button", { name: "Voltar ao financeiro" }).click();
  await page
    .getByRole("button", { name: /^Gráfico saídas agosto de 2026:/ })
    .click();
  await expect(
    page.getByRole("dialog").getByTestId("filtered-outflow"),
  ).toHaveText(total);
  await page.getByRole("button", { name: "Voltar ao financeiro" }).click();
  const category = page.getByRole("button", {
    name: /^Fornecedores novembro de 2026:/,
  });
  const categoryTotal = await category.innerText();
  await category.click();
  await expect(
    page.getByRole("dialog").getByTestId("filtered-outflow"),
  ).toHaveText(categoryTotal);
  await expect(
    page.getByRole("dialog").getByLabel("Tipo de movimentação"),
  ).toHaveValue("external-out");
});

test("E1-B: composição do saldo inclui transferências e origens nas datas corretas", async ({
  page,
}) => {
  await page.goto("/e1/b");
  await page.getByLabel("Atalho de período").selectOption("nov");
  await page.getByRole("button", { name: /^Detalhar saldo final:/ }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "Saldo inicial do extrato + entradas − saídas",
  );
  await page
    .getByRole("button", { name: /^Origem do saldo final Banco Jardim:/ })
    .click();
  await expect(
    page.getByRole("dialog", { name: "Extrato original" }),
  ).toContainText("01/11/2026 a 30/11/2026");
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: /^Entradas totais Banco Jardim:/ })
    .click();
  await expect(
    page.getByRole("dialog").getByLabel("Tipo de movimentação"),
  ).toHaveValue("in");
  await page
    .getByRole("button", { name: "Voltar à composição", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Saldo final do extrato",
  );
});

test("E1-B: falta de extrato não é saldo zero, classificação não bloqueia consulta e não há chamadas externas", async ({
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
  await page.goto("/e1/b");
  await page.getByLabel("Empresa", { exact: true }).selectOption("flora");
  await page.getByLabel("Atalho de período").selectOption("nov");
  await expect(page.locator(".ef-summary>div").last()).toContainText(
    "Não disponível",
  );
  await expect(page.locator(".ef-chart-month.partial")).toHaveCount(1);
  await page.getByRole("button", { name: /^Sem categoria total:/ }).click();
  await expect(
    page.getByRole("dialog").locator(".ef-movement-table tbody tr[tabindex]"),
  ).not.toHaveCount(0);
  await page.getByRole("button", { name: "Voltar ao financeiro" }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  if (!isMobile)
    await expect(
      page.getByRole("button", { name: "Menu financeiro" }),
    ).toBeHidden();
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});

test("E1: relatório exportado conserva cobertura parcial e saldos indisponíveis", async ({
  page,
}) => {
  await page.goto("/e1/b");
  await page.getByLabel("Empresa", { exact: true }).selectOption("flora");
  await page.getByLabel("Atalho de período").selectOption("nov");
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Exportar relatório", exact: true })
    .click();
  const zip = await JSZip.loadAsync(
    await readFile((await (await waiting).path())!),
  );
  const strings = await zip.file("xl/sharedStrings.xml")!.async("string");
  expect(strings).toContain("Não disponível");
  expect(strings).toContain("Parcial");
  expect(strings).toContain("Não calculável");
});

test("E1: capturas das alternativas financeiras", async ({
  page,
  isMobile,
}, info) => {
  const capture = async (name: string, fullPage = false) => {
    await page.mouse.move(0, 0);
    await page.screenshot({
      path: `docs/screenshots/${info.project.name}-e1-${name}.png`,
      fullPage,
      scale: "css",
    });
  };
  await page.goto("/e1/a");
  await expect(
    page.locator(".ef-movement-table tbody tr[tabindex]"),
  ).not.toHaveCount(0);
  await capture("a-movimentacoes", true);
  await page.getByLabel("Agrupar movimentações").selectOption("category");
  await capture("a-agrupamentos", true);
  await page.getByLabel("Agrupar movimentações").selectOption("none");
  await openPaper(page);
  await capture("detalhe");
  await page
    .getByRole("button", { name: "Extrato original", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  await capture("origem");
  await page
    .getByRole("button", { name: "Fechar detalhe", exact: true })
    .click();
  await page.getByLabel("Empresa", { exact: true }).selectOption("forma");
  await period(page, "2026-08-01", "2026-08-31");
  await nav(page, "Extratos importados", isMobile);
  await capture("cobertura", true);
  await page.evaluate((key) => localStorage.removeItem(key), key);
  await page.goto("/e1/b");
  await capture("b-financeiro", true);
  await page.getByRole("button", { name: /^Saídas novembro de 2026:/ }).click();
  await capture("b-detalhamento");
  await page.getByRole("button", { name: "Voltar ao financeiro" }).click();
  await page.getByLabel("Empresa", { exact: true }).selectOption("flora");
  await page.getByLabel("Atalho de período").selectOption("nov");
  await capture("b-parcial", true);
});
