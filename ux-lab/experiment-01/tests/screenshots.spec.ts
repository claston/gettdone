import { expect, test } from "@playwright/test";
import path from "node:path";
test("capturas das principais telas", async ({ page, isMobile }, testInfo) => {
  const capture = async (name: string, fullPage = true) => {
    await page.screenshot({
      path: path.join(
        "docs/screenshots",
        `${testInfo.project.name}-${name}.png`,
      ),
      fullPage,
      scale: "css",
    });
  };
  await page.goto("/");
  await capture("inicio");
  for (const route of ["a", "b", "c"]) {
    await page.goto(`/${route}`);
    await capture(route);
    if (route === "a")
      await page
        .getByRole("button", {
          name: "Abrir tarefa: cafe-aurora_extrato_2026-11.pdf",
          exact: true,
        })
        .click();
    if (route === "b")
      await page
        .getByRole("button", {
          name: "Abrir documento: cafe-aurora_extrato_2026-11.pdf",
          exact: true,
        })
        .click();
    if (route === "c") {
      await page
        .getByRole("button", { name: "Trabalhar com Café Aurora" })
        .click();
      await capture("c-cliente");
      await page
        .getByRole("button", { name: "Conferir documentos", exact: true })
        .click();
    }
    if (isMobile) {
      await capture(`${route}-revisao-dados`, false);
      await page.getByRole("tab", { name: "PDF original" }).click();
    }
    await expect(page.locator("canvas")).toBeVisible();
    await expect(
      page.getByRole("region", { name: "Documento original" }),
    ).toHaveAttribute("data-ready", "true");
    await capture(`${route}-revisao`, false);
  }
  await page.goto("/b");
  if (await page.getByRole("button", { name: "Fechar revisão" }).isVisible())
    await page.getByRole("button", { name: "Fechar revisão" }).click();
  await page
    .getByLabel("Selecionar cafe-aurora_extrato_2026-10.pdf", { exact: true })
    .check();
  await page.getByRole("button", { name: /Preparar exportação/ }).click();
  await capture("exportacao", false);
});
