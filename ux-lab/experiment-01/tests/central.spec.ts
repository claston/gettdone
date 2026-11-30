import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import JSZip from "jszip";
const key = "ofx-ux-lab-d-v1";
const card = (page: Page, id: string) =>
  page.getByRole("article", { name: `Relação ${id}`, exact: true });
async function navigate(page: Page, label: string, mobile: boolean) {
  if (mobile)
    await page
      .getByRole("button", { name: "Menu da Central", exact: true })
      .click();
  await page
    .getByRole("navigation", { name: "Central", exact: true })
    .getByRole("button", { name: new RegExp(`^${label}`) })
    .click();
}
async function client(page: Page, name: string, mobile: boolean) {
  await navigate(page, "Clientes", mobile);
  if (
    await page
      .getByRole("button", { name: "Todos os clientes", exact: true })
      .isVisible()
  )
    await page
      .getByRole("button", { name: "Todos os clientes", exact: true })
      .click();
  await page
    .getByRole("button", { name: `Abrir cliente ${name}`, exact: true })
    .click();
}
async function openTask(page: Page, id: string) {
  await page.getByTestId(`task-${id}`).click();
}
async function close(page: Page) {
  await page
    .getByRole("button", { name: "Fechar investigação", exact: true })
    .click();
}

test("D: pagamento, PIX e nota com confirmação, caminho inverso, rejeição e restauração", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "m-supplier");
  await expect(
    card(page, "rel-supplier-invoice").getByText("Sugestão · verificar"),
  ).toBeVisible();
  await card(page, "rel-supplier-invoice")
    .getByRole("button", { name: "Confirmar relação", exact: true })
    .click();
  await card(page, "rel-supplier-receipt")
    .getByRole("button", { name: "Confirmar relação", exact: true })
    .click();
  await card(page, "rel-supplier-invoice")
    .getByRole("button", { name: "Investigar documento" })
    .click();
  await expect(
    page.getByText(
      "O valor da nota está relacionado a pagamentos conhecidos. Isso não equivale a conciliação.",
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Investigar movimentação" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Voltar à investigação" }).click();
  await card(page, "rel-supplier-invoice")
    .getByRole("button", { name: "Desfazer confirmação" })
    .click();
  await card(page, "rel-supplier-invoice")
    .getByRole("button", { name: "Rejeitar sugestão" })
    .click();
  await page.getByText("1 sugestão rejeitada", { exact: true }).click();
  await card(page, "rel-supplier-invoice")
    .getByRole("button", { name: "Restaurar sugestão" })
    .click();
  await expect(
    card(page, "rel-supplier-invoice").getByText("Sugestão · verificar"),
  ).toBeVisible();
  await page.getByRole("button", { name: /^Histórico/ }).click();
  await expect(
    page.getByText("Sugestão rejeitada por você", { exact: true }),
  ).toBeVisible();
});

test("D: taxa explica o líquido, parcial não presume atraso e uma nota admite várias parcelas", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await openTask(page, "m-sales");
  await expect(page.locator(".d-equation")).toContainText("R$ 1.000,00");
  await expect(page.locator(".d-equation")).toContainText("R$ 30,00");
  await expect(page.locator(".d-equation")).toContainText("R$ 970,00");
  await card(page, "rel-sales")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await expect(page.getByText("EXPLICAÇÃO CONFIRMADA")).toBeVisible();
  await close(page);
  await openTask(page, "f-partial");
  await expect(page.locator(".d-invoice-coverage .remaining")).toContainText(
    "R$ 300,00",
  );
  await expect(
    page.getByText(
      "Esse valor não indica atraso ou inadimplência. Outros pagamentos podem não estar nesta base.",
    ),
  ).toBeVisible();
  await page.getByRole("button", { name: "Manter em acompanhamento" }).click();
  await expect(page.locator(".d-invoice-coverage .remaining")).toContainText(
    "R$ 300,00",
  );
  await close(page);
  await client(page, "Estúdio Forma", isMobile);
  await page
    .getByRole("navigation", { name: "Informações do cliente" })
    .getByRole("button", { name: /^Documentos/ })
    .click();
  await page.getByTestId("investigate-f-installments").click();
  await expect(page.locator(".d-invoice-coverage")).toContainText(
    "R$ 1.800,00",
  );
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(
    page.getByText(
      "O valor da nota está relacionado a pagamentos conhecidos. Isso não equivale a conciliação.",
    ),
  ).toBeVisible();
});

test("D: recebimento progressivo de todos os formatos e extrato repetido sem duplicar movimentos", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await openTask(page, "m-unknown");
  await expect(
    page.getByText("Nenhum apoio conhecido nesta base", { exact: true }),
  ).toBeVisible();
  await close(page);
  await navigate(page, "Recebidos", isMobile);
  await page
    .getByRole("button", { name: "Adicionar informações", exact: true })
    .click();
  const checkboxes = page
    .getByRole("dialog", { name: "Adicionar informações" })
    .getByRole("checkbox");
  for (const checkbox of await checkboxes.all()) await checkbox.check();
  await page.getByRole("button", { name: "Importar 7 exemplos" }).click();
  const result = page.getByRole("region", { name: "Resultado do recebimento" });
  await expect(result).toContainText("2 movimentações encontradas");
  await expect(result).toContainText("1 arquivo já havia sido recebido");
  await expect(result).toContainText("4 possíveis relações encontradas");
  await page
    .getByRole("button", { name: "Investigar o PIX de R$ 240" })
    .click();
  await expect(card(page, "rel-late")).toContainText(
    "A nova nota informa a referência PX-240",
  );
  await card(page, "rel-late")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await close(page);
  const before = await page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key)!).movements.length,
    key,
  );
  await page
    .getByRole("button", { name: "Adicionar informações", exact: true })
    .click();
  const dialog = page.getByRole("dialog", { name: "Adicionar informações" });
  for (const checkbox of await dialog.getByRole("checkbox").all())
    await checkbox.uncheck();
  await page
    .getByLabel("Importar Mesmo extrato do Café Aurora", { exact: true })
    .check();
  await page
    .getByRole("button", { name: "Importar 1 exemplo", exact: true })
    .click();
  await expect(page.getByText("Estes arquivos já estavam aqui")).toBeVisible();
  expect(
    await page.evaluate(
      (key) => JSON.parse(localStorage.getItem(key)!).movements.length,
      key,
    ),
  ).toBe(before);
});

test("D: valores iguais continuam incertos e não permitem alocar duas vezes o mesmo pagamento", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "m-equal");
  await expect(
    page.getByText("Evidência insuficiente", { exact: true }),
  ).toHaveCount(2);
  await card(page, "rel-equal-a")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await card(page, "rel-equal-b")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "O valor disponível para esta relação é R$ 0,00",
  );
  await expect(
    card(page, "rel-equal-b").getByText("Evidência insuficiente"),
  ).toBeVisible();
  await card(page, "rel-equal-b")
    .getByRole("button", { name: "Rejeitar sugestão" })
    .click();
  await card(page, "rel-equal-a")
    .getByRole("button", { name: "Desfazer confirmação" })
    .click();
});

test("D: transferência mantém os dois lados e a decisão humana é reversível", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "m-transfer-out");
  await expect(page.getByLabel("Natureza da movimentação")).toHaveValue(
    "unknown",
  );
  await card(page, "rel-transfer")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await expect(page.getByLabel("Natureza da movimentação")).toHaveValue(
    "transfer",
  );
  await card(page, "rel-transfer")
    .getByRole("button", { name: "Investigar movimentação" })
    .click();
  await expect(page.getByLabel("Natureza da movimentação")).toHaveValue(
    "transfer",
  );
  await expect(page.locator(".d-investigation-amount")).toContainText(
    "R$ 2.500,00",
  );
  await card(page, "rel-transfer")
    .getByRole("button", { name: "Desfazer confirmação" })
    .click();
  await expect(page.getByLabel("Natureza da movimentação")).toHaveValue(
    "unknown",
  );
});

test("D: correção rastreável, original PDF, histórico, desfazer e retomada", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "m-correction");
  const original = await page.evaluate(
    (key) => JSON.stringify(JSON.parse(localStorage.getItem(key)!).sources),
    key,
  );
  await page
    .getByRole("button", { name: "Corrigir com base no original" })
    .click();
  await page.getByLabel("Valor corrigido").fill("-870,00");
  await page
    .getByLabel("Motivo da correção")
    .fill("Conferido no trecho do extrato.");
  await page
    .getByRole("button", { name: "Salvar correção", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Marcar campos como revisados" })
    .click();
  await page
    .getByLabel("Anotação da investigação")
    .fill("Valor verificado no original.");
  await page.reload();
  await expect(page.getByLabel("Anotação da investigação")).toHaveValue(
    "Valor verificado no original.",
  );
  await page
    .locator(".d-state-line")
    .getByRole("button", { name: "Ver origem", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Abrir arquivo integral", exact: true })
    .click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  const waiting = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Baixar arquivo original", exact: true })
    .click();
  const file = await waiting;
  expect(
    (await readFile((await file.path())!))
      .toString("latin1")
      .replace(/\s/g, "")
      .includes("-R$870,00"),
  ).toBe(true);
  await page.getByRole("button", { name: /^Histórico/ }).click();
  await expect(
    page.getByText("Informação extraída corrigida por você", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Desfazer última correção" }).click();
  await page
    .getByRole("button", { name: "Informações relacionadas", exact: true })
    .click();
  await expect(
    page.getByText("Confira o valor extraído", { exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      (key) => JSON.stringify(JSON.parse(localStorage.getItem(key)!).sources),
      key,
    ),
  ).toBe(original);
});

test("D: identificação, suspeita de cópia e decisões preservam os arquivos", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "f-unidentified");
  await page.getByLabel("Cliente da informação").selectOption("c3");
  await page.getByLabel("Mês da informação").selectOption("2026-11");
  await page.getByRole("button", { name: "Confirmar identificação" }).click();
  await close(page);
  await expect(page.getByTestId("task-f-unidentified")).toHaveCount(0);
  await openTask(page, "receipt-copy");
  await page
    .getByRole("button", { name: "Marcar como cópia", exact: true })
    .click();
  await expect(
    page.getByText("Cópia preservada fora da seleção de dados", {
      exact: true,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Desfazer decisão sobre a cópia" })
    .click();
  await expect(
    page.getByText("Este arquivo pode ser uma cópia", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Manter como distinto" }).click();
  await expect(
    page.getByText("Mantido como documento distinto", { exact: true }),
  ).toBeVisible();
});

test("D: corrigir uma relação restaura documento e parcela anteriores ao desfazer", async ({
  page,
}) => {
  await page.goto("/d");
  await openTask(page, "m-supplier");
  const relation = card(page, "rel-supplier-invoice");
  await relation
    .getByRole("button", { name: "Corrigir relação", exact: true })
    .click();
  await page
    .getByLabel("Valor da relação rel-supplier-invoice", { exact: true })
    .fill("1000,00");
  await relation
    .getByRole("button", { name: "Salvar relação corrigida" })
    .click();
  await expect(relation.locator(".d-allocation")).toContainText("R$ 1.000,00");
  await relation
    .getByRole("button", { name: "Desfazer correção da relação" })
    .click();
  await expect(relation.locator(".d-allocation")).toContainText("R$ 1.250,00");
  await expect(relation.getByText("Sugestão · verificar")).toBeVisible();
});

test("D: conversor entrega arquivos antes de usar a Central e a transição preserva a conta", async ({
  page,
}) => {
  await page.goto("/d?view=converter");
  const before = await page.evaluate(
    (key) => JSON.parse(localStorage.getItem(key)!).movements.length,
    key,
  );
  await page
    .getByRole("button", { name: "Converter extrato de exemplo" })
    .click();
  for (const format of ["OFX", "Excel"]) {
    const waiting = page.waitForEvent("download");
    await page
      .getByRole("button", { name: `Baixar ${format}`, exact: true })
      .click();
    const file = await waiting;
    const bytes = await readFile((await file.path())!);
    if (format === "OFX")
      expect(bytes.toString("utf8")).toContain("<TRNAMT>-1590.00</TRNAMT>");
    else {
      const zip = await JSZip.loadAsync(bytes);
      expect(
        await zip.file("xl/worksheets/sheet1.xml")!.async("string"),
      ).toContain("-1590");
    }
  }
  expect(
    await page.evaluate(
      (key) => JSON.parse(localStorage.getItem(key)!).movements.length,
      key,
    ),
  ).toBe(before);
  await page
    .getByRole("button", { name: "Continuar com estas informações na Central" })
    .click();
  await expect(page.getByLabel("Conta bancária")).toHaveValue(
    "Banco Jardim · 5080-1",
  );
  expect(
    await page.evaluate(
      (key) => JSON.parse(localStorage.getItem(key)!).movements.length,
      key,
    ),
  ).toBe(before + 2);
  await page.reload();
  await expect(page.getByLabel("Conta bancária")).toHaveValue(
    "Banco Jardim · 5080-1",
  );
  await expect(page.getByTestId("investigate-m-converter-1")).toBeVisible();
});

test("D: associação manual, próxima pendência e busca na carteira", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await page.getByLabel("Pesquisar informações").fill("240");
  await openTask(page, "m-unknown");
  await page
    .getByRole("button", { name: "Relacionar outra informação", exact: true })
    .click();
  await page
    .getByLabel("Informação para relacionar")
    .selectOption("f-no-payment");
  await page.getByLabel("Valor da nova relação").fill("240,00");
  await page.getByRole("button", { name: "Confirmar nova relação" }).click();
  await expect(
    page.getByText("Confirmação humana", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Investigar documento" }).click();
  await expect(page.locator(".d-invoice-coverage .remaining")).toContainText(
    "R$ 520,00",
  );
  await page.getByRole("button", { name: "Desfazer confirmação" }).click();
  await expect(page.locator(".d-invoice-coverage .remaining")).toContainText(
    "R$ 760,00",
  );
  await close(page);
  await page.getByLabel("Pesquisar informações").fill("");
  await openTask(page, "m-correction");
  await page
    .getByRole("button", { name: "Próxima pendência", exact: true })
    .click();
  await expect(page.locator(".d-investigation-amount")).not.toContainText(
    "780,00",
  );
  await close(page);
  await navigate(page, "Clientes", isMobile);
  await page.getByLabel("Pesquisar informações").fill("Gráfica");
  await expect(
    page.getByRole("button", {
      name: "Abrir cliente Estúdio Forma",
      exact: true,
    }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", {
      name: "Abrir cliente Café Aurora",
      exact: true,
    }),
  ).toHaveCount(0);
});

test("D: pesquisa por fornecedor, valor, data e documento preserva contexto e exporta somente relações confirmadas", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await openTask(page, "m-sales");
  await card(page, "rel-sales")
    .getByRole("button", { name: "Confirmar relação" })
    .click();
  await close(page);
  await client(page, "Café Aurora", isMobile);
  for (const query of [
    "1250",
    "Papelaria",
    "05/11/2026",
    "cafe-aurora_extrato_2026-11.pdf",
  ]) {
    await page.getByLabel("Pesquisar informações").fill(query);
    await expect(page.getByTestId("investigate-m-supplier")).toBeVisible();
  }
  await page.getByLabel("Pesquisar informações").fill("");
  await page
    .getByLabel("Selecionar informação m-supplier", { exact: true })
    .check();
  await page
    .getByLabel("Selecionar informação m-sales", { exact: true })
    .check();
  await page.reload();
  await expect(page.getByLabel("Período da Central")).toHaveValue("2026-11");
  await expect(
    page.getByLabel("Selecionar informação m-sales", { exact: true }),
  ).toBeChecked();
  await page
    .getByRole("button", { name: "Preparar seleção", exact: true })
    .click();
  for (const format of ["Excel", "OFX", "ZIP"]) {
    await page.getByLabel(`Formato ${format}`, { exact: true }).check();
    const waiting = page.waitForEvent("download");
    await page
      .getByRole("button", { name: "Baixar informações", exact: true })
      .click();
    const bytes = await readFile((await (await waiting).path())!);
    if (format === "OFX") {
      const ofx = bytes.toString("utf8");
      expect(ofx).toContain("<TRNAMT>970.00</TRNAMT>");
      expect(ofx).not.toContain("<TRNAMT>-30.00</TRNAMT>");
    } else if (format === "Excel") {
      const zip = await JSZip.loadAsync(bytes);
      const strings = await zip.file("xl/sharedStrings.xml")!.async("string");
      expect(strings).toContain("r-sales");
      expect(strings).not.toContain("f-supplier");
    } else {
      const zip = await JSZip.loadAsync(bytes);
      expect(Object.keys(zip.files).some((name) => name.endsWith(".pdf"))).toBe(
        true,
      );
      expect(Object.keys(zip.files).some((name) => name.endsWith(".csv"))).toBe(
        true,
      );
    }
  }
});

test("D: exportação exclui campos não revisados e abre exatamente a informação a verificar", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await client(page, "Estúdio Forma", isMobile);
  await page
    .getByLabel("Selecionar informação m-correction", { exact: true })
    .check();
  await page
    .getByLabel("Selecionar informação m-installment-1", { exact: true })
    .check();
  await page.getByRole("button", { name: "Preparar seleção" }).click();
  await expect(page.getByText("1 informação ficará de fora")).toBeVisible();
  await page.getByRole("button", { name: "Ver informações excluídas" }).click();
  await expect(page.locator(".d-investigation-hero")).toContainText(
    "Gráfica Traço",
  );
  await expect(
    page.getByText("Confira o valor extraído", { exact: true }),
  ).toBeVisible();
});

test("D: nota sem pagamento conhecido, teclado, reset isolado e navegação sem serviços externos", async ({
  page,
  isMobile,
}) => {
  const external: string[] = [];
  page.on("request", (r) => {
    if (
      /^https?:/.test(r.url()) &&
      !r.url().startsWith("http://127.0.0.1:4175/")
    )
      external.push(r.url());
  });
  await page.goto("/a");
  const abc = await page.evaluate(() =>
    localStorage.getItem("ofx-ux-lab-01-v1"),
  );
  await page.goto("/d");
  await client(page, "Café Aurora", isMobile);
  await page
    .getByRole("navigation", { name: "Informações do cliente" })
    .getByRole("button", { name: /^Documentos/ })
    .click();
  await page.getByTestId("investigate-f-no-payment").click();
  await expect(
    page.getByText("Nenhuma movimentação conhecida para esta nota"),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  if (isMobile)
    await page.getByRole("button", { name: "Menu da Central" }).click();
  await page.getByRole("button", { name: "Reiniciar cenários D" }).click();
  await page
    .getByRole("button", { name: /Base parcialmente organizada/ })
    .click();
  await expect(
    page.getByRole("heading", { name: "Dê contexto aos números." }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => localStorage.getItem("ofx-ux-lab-01-v1")),
  ).toBe(abc);
  expect(external).toEqual([]);
});

test("D: busca nas pendências do cliente limita a investigação e o preparo", async ({
  page,
  isMobile,
}) => {
  await page.goto("/d");
  await client(page, "Café Aurora", isMobile);
  await page
    .getByRole("navigation", { name: "Informações do cliente" })
    .getByRole("button", { name: /^Atenção/ })
    .click();
  await page.getByLabel("Pesquisar informações").fill("970");
  await expect(page.locator(".d-client-attention-list > button")).toHaveCount(
    1,
  );
  await expect(page.getByLabel("Conta bancária")).toHaveCount(0);
  await page
    .getByRole("button", { name: "Reutilizar informações", exact: true })
    .click();
  await expect(
    page.getByText("1 informação revisada selecionada", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Voltar", exact: true }).click();
  await page.locator(".d-client-attention-list > button").click();
  await expect(page.locator(".d-investigation-hero")).toContainText(
    "Rede Velo",
  );
  await close(page);
  await expect(page.getByLabel("Pesquisar informações")).toHaveValue("970");
  await page.getByLabel("Pesquisar informações").fill("sem-resultados");
  await expect(page.locator(".d-client-attention-list > button")).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("button", { name: "Reutilizar informações", exact: true }),
  ).toBeDisabled();
});

test("D: capturas das experiências principais", async ({
  page,
  isMobile,
}, info) => {
  const capture = async (name: string, fullPage = false) =>
    page.screenshot({
      path: `docs/screenshots/${info.project.name}-d-${name}.png`,
      fullPage,
      scale: "css",
    });
  await page.goto("/d");
  await capture("trabalho", true);
  await openTask(page, "m-supplier");
  await capture("investigacao");
  await page
    .locator(".d-state-line")
    .getByRole("button", { name: "Ver origem", exact: true })
    .click();
  await page.getByRole("button", { name: "Abrir arquivo integral" }).click();
  await expect(
    page.getByRole("region", { name: "Documento original" }),
  ).toHaveAttribute("data-ready", "true");
  await capture("origem");
  await close(page);
  await openTask(page, "f-partial");
  await capture("pagamento-parcial");
  await close(page);
  await client(page, "Café Aurora", isMobile);
  await capture("cliente", true);
  await page
    .getByLabel("Selecionar informação m-sales", { exact: true })
    .check();
  await page.getByRole("button", { name: "Preparar seleção" }).click();
  await capture("reutilizacao");
  await page.getByRole("button", { name: "Voltar", exact: true }).click();
  await navigate(page, "Recebidos", isMobile);
  await page
    .getByRole("button", { name: "Adicionar informações", exact: true })
    .click();
  await page.getByRole("button", { name: "Importar 2 exemplos" }).click();
  await capture("recebidos", true);
  await page.goto("/d?view=converter");
  await page
    .getByRole("button", { name: "Converter extrato de exemplo" })
    .click();
  await capture("conversor", true);
});
