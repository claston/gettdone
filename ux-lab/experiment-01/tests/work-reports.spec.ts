import { test, expect, type Page } from "@playwright/test";

async function finance(page: Page) {
  await page.goto("/e3");
  const menu = page.getByRole("button", { name: "Menu", exact: true });
  if (await menu.isVisible()) await menu.click();
  await page
    .getByRole("button", { name: "Central Financeira", exact: true })
    .click();
}

test("E3: resumo mensal detalha entradas e saldos até o original sem mudar o contexto", async ({
  page,
}) => {
  await finance(page);
  await page
    .getByRole("button", { name: "Resumo mensal", exact: true })
    .last()
    .click();
  await expect(
    page.getByRole("heading", { name: "Resumo mensal", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /^Detalhar entradas:/ }).click();
  const dialog = page.getByRole("dialog").last();
  await expect(
    dialog.locator('[data-testid^="finance-row-"]').first(),
  ).toBeVisible();
  await expect(dialog.getByLabel("Tipo de movimentação")).toHaveValue(
    "external-in",
  );
  await page
    .getByRole("button", { name: "Voltar ao financeiro", exact: true })
    .click();
  await page.getByRole("button", { name: /^Detalhar saldo inicial:/ }).click();
  await page
    .getByRole("button", { name: /^Origem do saldo inicial Banco Jardim:/ })
    .click();
  await expect(page.getByRole("dialog").last()).toContainText(
    "aurora_jardim_2026-10",
  );
  await page
    .getByRole("button", { name: "Revisar documento de origem", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Voltar ao Financeiro", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Resumo mensal", exact: true }),
  ).toBeVisible();
  await expect(page.getByLabel("Período no Financeiro")).toHaveValue("2026-10");
  expect(await page.evaluate(() => document.body.style.overflow)).not.toBe(
    "hidden",
  );
});

test("E3: contas e cobertura usam somente extratos enviados, persistem e tratam lacunas", async ({
  page,
}) => {
  await finance(page);
  await page
    .getByRole("button", { name: "Contas bancárias", exact: true })
    .last()
    .click();
  await expect(
    page.getByRole("heading", { name: "Contas bancárias", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Período no Financeiro").selectOption("2026-11");
  await expect(page.getByText(/A consulta é parcial/)).toBeVisible();
  await expect(
    page.getByRole("button", { name: /^Origem do saldo final/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Extratos 0", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Cobertura dos extratos" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: /Sem extrato.*Banco Jardim/ }),
  ).toBeVisible();
  await page.getByLabel("Período no Financeiro").selectOption("oct-nov");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page
    .getByRole("button", { name: /Período coberto.*Banco Jardim.*outubro/ })
    .click();
  await expect(
    page.getByRole("button", {
      name: "Revisar documento de origem",
      exact: true,
    }),
  ).toHaveCount(1);
  await expect(page.getByLabel("Data inicial")).toHaveValue("2026-10-01");
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Extratos recebidos" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", {
      name: "Revisar documento de origem",
      exact: true,
    }),
  ).toHaveCount(1);
});

test("E3: capturas de cabeçalhos compactos e visões financeiras", async ({
  page,
}, info) => {
  await page.goto("/e3");
  const size = await page
    .locator(".w-page-heading h1")
    .evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  expect(size).toBeLessThanOrEqual(22);
  await finance(page);
  for (const [label, file] of [
    ["Resumo mensal", "resumo"],
    ["Contas bancárias", "contas"],
    ["Extratos 2", "cobertura"],
  ]) {
    await page.getByRole("button", { name: label, exact: true }).last().click();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.screenshot({
      path: `docs/screenshots/${info.project.name}-e3-${file}.png`,
      fullPage: true,
      scale: "css",
    });
  }
});
