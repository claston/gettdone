import { test, expect, type Page } from "@playwright/test";

const area = async (page: Page, name: string) => {
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("button", { name, exact: true }).click();
};
const tab = async (page: Page, name: string) => {
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  if (await menu.isVisible()) await menu.click();
  await page
    .getByRole("navigation", { name: "Fila de trabalho" })
    .getByRole("button", { name: new RegExp(name) })
    .click();
};
test.beforeEach(async ({ page }) => {
  await page.goto("/e3");
});

test("fila de trabalho sem conversor nem documentos no nível do cliente", async ({
  page,
  isMobile,
}) => {
  await expect(
    page.getByRole("heading", { name: "Menos pendências. Mais feito." }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Importar documentos", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: /Conversor/ })).toHaveCount(0);
  expect(
    await page.getByRole("button", { name: "Menu", exact: true }).isVisible(),
  ).toBe(isMobile);
  if (isMobile) {
    const name = await page
      .getByTestId("doc-forma-identify")
      .locator(".w-task-name")
      .boundingBox();
    expect(name!.width).toBeGreaterThan(200);
    const row = await page.getByTestId("doc-forma-identify").boundingBox();
    expect(row!.height).toBeLessThan(190);
  }
  await page.getByRole("textbox", { name: "Buscar documentos" }).fill("Flora");
  await expect(page.getByTestId("doc-flora-difference")).toBeVisible();
  await expect(page.getByTestId("doc-forma-identify")).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("textbox", { name: "Buscar documentos" }),
  ).toHaveValue("Flora");
});

test("conferência corrige o extrato e não envia automaticamente", async ({
  page,
}) => {
  await page
    .getByTestId("doc-flora-difference")
    .getByRole("button", { name: /^Abrir / })
    .click();
  await expect(
    page.getByText("Diferença a conferir", { exact: true }),
  ).toBeVisible();
  const confirm = page.getByRole("button", { name: "Confirmar e próximo" });
  await expect(confirm).toBeDisabled();
  const value = page.getByRole("textbox", {
    name: "Valor do movimento 1",
    exact: true,
  });
  const current = await value.inputValue();
  const cents =
    Math.round(Number(current.replaceAll(".", "").replace(",", ".")) * 100) -
    5000;
  await value.fill(
    (cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2 }),
  );
  await value.press("Tab");
  await expect(page.getByText("Sem diferença", { exact: true })).toBeVisible();
  await confirm.click();
  // Sequential review may advance to the next pending document.
  if (await page.getByRole("button", { name: "Voltar à fila" }).isVisible())
    await page.getByRole("button", { name: "Voltar à fila" }).click();
  const persisted = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!),
  );
  expect(persisted.deliveries).toHaveLength(2);
  expect(
    persisted.docs.find((d: { id: string }) => d.id === "flora-difference")
      .reviewedVersion,
  ).toBe(2);
});

test("identifica a empresa e a conta sem gerar movimentos", async ({
  page,
}) => {
  await page
    .getByTestId("doc-forma-identify")
    .getByRole("button", { name: /^Abrir / })
    .click();
  await page.getByLabel("Cliente do documento").selectOption("forma");
  await page.getByLabel("Conta do documento").selectOption("forma-2");
  await page.getByRole("button", { name: "Confirmar e próximo" }).click();
  expect(
    await page.evaluate(
      () =>
        JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).deliveries.length,
    ),
  ).toBe(2);
});

test("envio explícito inclui todos os movimentos e mostra extratos recebidos", async ({
  page,
}) => {
  await area(page, "Central Financeira");
  await page.getByLabel("Tipo de movimentação").selectOption("out");
  await area(page, "Central de Documentos");
  await tab(page, "Conferidos");
  await page.getByTestId("doc-aurora-ready").getByRole("checkbox").check();
  await page.getByRole("button", { name: "Enviar para…", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText("37 movimentos");
  expect(
    await page.evaluate(
      () =>
        JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).deliveries.length,
    ),
  ).toBe(2);
  await page
    .getByRole("button", { name: "Confirmar envio ao Financeiro" })
    .click();
  await page.getByRole("button", { name: "Ver no Financeiro" }).click();
  await expect(
    page.getByRole("heading", { name: "Movimentações", exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/A consulta é parcial/)).toBeVisible();
  await expect(page.getByLabel("Tipo de movimentação")).toHaveValue("all");
  await expect(page.locator('[data-testid^="finance-row-"]')).toHaveCount(37);
  await page.getByRole("button", { name: "Extratos 1", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Extratos recebidos" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Importar documentos" }),
  ).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Extratos recebidos" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Movimentações 37", exact: true })
    .click();
  await page.getByLabel("Tipo de movimentação").selectOption("out");
  await page.getByRole("button", { name: "Extratos 1", exact: true }).click();
  await page
    .getByRole("button", { name: "Ver movimentos", exact: true })
    .click();
  await expect(page.getByLabel("Tipo de movimentação")).toHaveValue("all");
  await expect(page.locator('[data-testid^="finance-row-"]')).toHaveCount(37);
});

test("seleção mista exige excluir documento de apoio sem criar lançamento", async ({
  page,
}) => {
  await tab(page, "Conferidos");
  await page.getByTestId("doc-aurora-ready").getByRole("checkbox").check();
  await page.getByTestId("doc-invoice").getByRole("checkbox").check();
  await page.getByRole("button", { name: "Enviar para…", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Confirmar envio ao Financeiro" }),
  ).toBeDisabled();
  await page
    .getByRole("dialog")
    .locator(".w-send-item")
    .filter({ hasText: "aurora_nota" })
    .getByRole("checkbox")
    .uncheck();
  await page
    .getByRole("button", { name: "Confirmar envio ao Financeiro" })
    .click();
  expect(
    await page.evaluate(
      () =>
        JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).deliveries.length,
    ),
  ).toBe(3);
});

test("Financeiro revisa a origem, exige motivo e preserva consulta até confirmação", async ({
  page,
}) => {
  await area(page, "Central Financeira");
  const row = page.locator('[data-testid^="finance-row-"]').first();
  const before = await row.locator(".ef-description-link").textContent();
  await row.locator(".ef-description-link").click();
  await page
    .getByRole("button", { name: "Revisar documento de origem" })
    .click();
  const field = page
    .getByRole("textbox", { name: /Descrição do movimento/ })
    .first();
  const original = await field.inputValue();
  await field.fill("Pagamento conferido na origem E3");
  await field.press("Tab");
  const previous = await page.evaluate(() =>
    JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!),
  );
  expect(
    previous.deliveries
      .flatMap((d: { rows: { description: string }[] }) => d.rows)
      .some(
        (r: { description: string }) =>
          r.description === "Pagamento conferido na origem E3",
      ),
  ).toBe(false);
  await page
    .getByRole("button", { name: "Confirmar correção no Financeiro" })
    .click();
  await expect(
    page.getByRole("button", { name: "Confirmar atualização" }),
  ).toBeDisabled();
  await page
    .getByLabel("Motivo da correção")
    .fill("Descrição conferida no documento original");
  await page.getByRole("button", { name: "Confirmar atualização" }).click();
  await page.getByRole("button", { name: "Histórico", exact: true }).click();
  await expect(page.getByRole("dialog")).toContainText(original);
  await expect(page.getByRole("dialog")).toContainText(
    "Descrição conferida no documento original",
  );
  await page.getByRole("button", { name: "Fechar janela" }).click();
  await page.getByRole("button", { name: "Voltar ao Financeiro" }).click();
  await expect(
    page.getByText("Pagamento conferido na origem E3", { exact: true }),
  ).toBeVisible();
  expect(before).toBeTruthy();
});

test("upload real preserva bytes e não inventa extração, inclusive cópia renomeada", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Importar documentos", exact: true })
    .click();
  await page.getByLabel("Escolher arquivos").setInputFiles({
    name: "documento.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("Documento original sem extração. R$ 123,45"),
  });
  await expect(page.getByRole("status")).toContainText("1 arquivo");
  await page.getByLabel("Escolher arquivos").setInputFiles({
    name: "copia.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("Documento original sem extração. R$ 123,45"),
  });
  await expect(page.getByRole("status")).toContainText("não foi");
  await page.getByRole("button", { name: "Voltar aos documentos" }).click();
  await page
    .getByRole("button", { name: "Abrir documento.txt", exact: true })
    .click();
  await expect(page.getByText(/Este protótipo não extrai dados/)).toBeVisible();
  const docs = await page.evaluate(
    () => JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).docs,
  );
  expect(docs.filter((d: { uploaded: boolean }) => d.uploaded)).toHaveLength(1);
  expect(docs.find((d: { uploaded: boolean }) => d.uploaded).rows).toHaveLength(
    0,
  );
  expect(
    Buffer.from(
      docs
        .find((d: { uploaded: boolean }) => d.uploaded)
        .originalData.split(",")[1],
      "base64",
    ).toString("utf8"),
  ).toBe("Documento original sem extração. R$ 123,45");
});

test("importa novos exemplos, confere e envia sem criar movimentos ao receber", async ({
  page,
}) => {
  await page
    .getByRole("button", { name: "Importar documentos", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Importar exemplos selecionados" })
    .click();
  await expect(page.getByTestId("doc-aurora-new")).toBeVisible();
  expect(
    await page.evaluate(
      () =>
        JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).deliveries.length,
    ),
  ).toBe(2);
  await page
    .getByTestId("doc-aurora-new")
    .getByRole("button", { name: /^Abrir / })
    .click();
  await page.getByRole("button", { name: "Confirmar e próximo" }).click();
  if (await page.getByRole("button", { name: "Voltar à fila" }).isVisible())
    await page.getByRole("button", { name: "Voltar à fila" }).click();
  await tab(page, "Conferidos");
  await page.getByTestId("doc-aurora-new").getByRole("checkbox").check();
  await page.getByRole("button", { name: "Enviar para…", exact: true }).click();
  await page
    .getByRole("button", { name: "Confirmar envio ao Financeiro" })
    .click();
  await page.getByRole("button", { name: "Ver no Financeiro" }).click();
  await expect(page.locator('[data-testid^="finance-row-"]')).toHaveCount(37);
  await page.reload();
  await expect(page.locator('[data-testid^="finance-row-"]')).toHaveCount(37);
});

test("reiniciar E3 preserva os outros experimentos e permite cancelar", async ({
  page,
}) => {
  await page.evaluate(() => {
    for (const key of [
      "ofx-ux-lab-01-v1",
      "ofx-ux-lab-e1-v1",
      "ofx-ux-lab-e2-v1",
    ])
      localStorage.setItem(key, "estado preservado");
  });
  await page.getByRole("textbox", { name: "Buscar documentos" }).fill("Flora");
  await area(page, "Reiniciar Experimento 3");
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  // The mobile menu remains open after cancellation.
  const closeMenu = page.getByRole("button", { name: "Fechar navegação" });
  if (await closeMenu.isVisible()) await closeMenu.click();
  await expect(
    page.getByRole("textbox", { name: "Buscar documentos" }),
  ).toHaveValue("Flora");
  await area(page, "Reiniciar Experimento 3");
  await page.getByRole("button", { name: "Reiniciar demonstração" }).click();
  await expect(
    page.getByRole("textbox", { name: "Buscar documentos" }),
  ).toHaveValue("");
  expect(
    await page.evaluate(() =>
      ["ofx-ux-lab-01-v1", "ofx-ux-lab-e1-v1", "ofx-ux-lab-e2-v1"].map((key) =>
        localStorage.getItem(key),
      ),
    ),
  ).toEqual(["estado preservado", "estado preservado", "estado preservado"]);
});

test("exportação é ação contextual e não envia ao Financeiro", async ({
  page,
}) => {
  await tab(page, "Conferidos");
  await page
    .getByTestId("doc-aurora-ready")
    .getByRole("button", { name: /^Abrir / })
    .click();
  await page
    .getByRole("button", { name: "Exportar como", exact: true })
    .click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "OFX", exact: true }).click();
  expect((await download).suggestedFilename()).toMatch(/\.ofx$/);
  expect(
    await page.evaluate(
      () =>
        JSON.parse(localStorage.getItem("ofx-ux-lab-e3-v1")!).deliveries.length,
    ),
  ).toBe(2);
});

test("capturas e ausência de erro no desktop e celular", async ({
  page,
}, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await expect(page.getByTestId("doc-flora-difference")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: `docs/screenshots/${info.project.name}-e3-fila.png`,
    scale: "css",
    fullPage: true,
  });
  await page
    .getByTestId("doc-flora-difference")
    .getByRole("button", { name: /^Abrir / })
    .click();
  if (info.project.name === "desktop")
    await expect(page.locator('.pdf-preview[data-ready="true"]')).toBeVisible();
  await page.screenshot({
    path: `docs/screenshots/${info.project.name}-e3-revisao.png`,
    scale: "css",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Voltar à fila" }).click();
  await area(page, "Central Financeira");
  await expect(
    page.locator('[data-testid^="finance-row-"]').first(),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: `docs/screenshots/${info.project.name}-e3-movimentacoes.png`,
    scale: "css",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Extratos 2", exact: true }).click();
  await page.screenshot({
    path: `docs/screenshots/${info.project.name}-e3-extratos.png`,
    scale: "css",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
