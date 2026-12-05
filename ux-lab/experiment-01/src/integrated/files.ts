import ExcelJS from "exceljs";
import { download } from "../files";
import {
  accountLabel,
  companyName,
  coverage,
  dateLabel,
  monthContexts,
  position,
  totals,
  categoryLabel,
  sourceTemplates,
  type Context,
  type FinanceState,
  type Movement,
} from "./model";
export { download };
const headings = [
  "Data",
  "Descrição para consulta",
  "Descrição bancária original",
  "Pagador / recebedor",
  "Categoria",
  "Conta bancária",
  "Entrada (R$)",
  "Saída (R$)",
  "Valor original (R$)",
  "Transferência conhecida",
  "Arquivo de origem",
  "Referência",
  "Observação",
];
const fields = (r: Movement, s?: FinanceState) => [
  dateLabel(r.date),
  r.description,
  r.originalDescription,
  r.counterparty || "Não identificado",
  categoryLabel(r),
  accountLabel(r.accountId, s),
  r.amount > 0 ? r.amount / 100 : 0,
  r.amount < 0 ? -r.amount / 100 : 0,
  r.originalAmount / 100,
  r.transfer ? "Sim" : "Não",
  s?.files.find(
    (f) => f.sourceId === r.sourceId && s.documentIds.includes(f.id),
  )?.name ?? sourceTemplates.find((source) => source.id === r.sourceId)!.name,
  r.reference,
  r.note,
];
export const tableText = (rows: Movement[], s?: FinanceState) =>
  [
    headings.join("\t"),
    ...rows.map((r) =>
      fields(r, s)
        .map((v) => String(v).replace(/[\t\r\n]/g, " "))
        .join("\t"),
    ),
  ].join("\n");
export async function exportRows(
  s: FinanceState,
  ctx: Context,
  rows: Movement[],
  format: "csv" | "xlsx",
) {
  const file = `${ctx.companyId}_movimentacoes_${ctx.from}_${ctx.to}`;
  if (format === "csv") {
    const csv = (v: string | number) =>
      `"${(typeof v === "number" ? v.toFixed(2).replace(".", ",") : /^[=+@-]/.test(v) ? `'${v}` : v).replaceAll('"', '""')}"`;
    return {
      blob: new Blob(
        [
          "\ufeff" +
            [
              headings.map(csv).join(";"),
              ...rows.map((r) => fields(r, s).map(csv).join(";")),
            ].join("\r\n"),
        ],
        { type: "text/csv;charset=utf-8" },
      ),
      name: `${file}.csv`,
    };
  }
  const wb = new ExcelJS.Workbook();
  wb.creator = "OFX Simples UX Lab — E.1";
  const sheet = wb.addWorksheet("Movimentações");
  sheet.addRow(headings);
  rows.forEach((r) => sheet.addRow(fields(r, s)));
  sheet.autoFilter = { from: "A1", to: "M1" };
  sheet.columns.forEach((c, i) => {
    c.width = [1, 2].includes(i) ? 52 : i === 3 ? 30 : 22;
    if ([6, 7, 8].includes(i)) c.numFmt = "#,##0.00;[Red]-#,##0.00";
  });
  const t = totals(rows);
  const scope = wb.addWorksheet("Consulta");
  scope.addRows([
    ["Campo", "Valor"],
    ["Empresa", companyName(ctx.companyId, s)],
    ["Início", dateLabel(ctx.from)],
    ["Fim", dateLabel(ctx.to)],
    [
      "Contas",
      ctx.accountIds.length
        ? ctx.accountIds.map((id) => accountLabel(id, s)).join("; ")
        : "Todas as contas cadastradas da empresa",
    ],
    ["Quantidade exportada", rows.length],
    ["Entradas selecionadas", t.inflow / 100],
    ["Saídas selecionadas", t.outflow / 100],
    ["Variação selecionada", t.net / 100],
    [
      "Cobertura",
      coverage(s, ctx).complete
        ? "Período coberto nas contas selecionadas"
        : "Parcial: consulte a aba Cobertura",
    ],
    [
      "Limite",
      "Os totais das linhas selecionadas não são o saldo da empresa. Dados fictícios; não representam lucro, receita ou despesa contábil.",
    ],
  ]);
  const gaps = wb.addWorksheet("Cobertura");
  gaps.addRow(["Conta", "De", "Até", "Situação"]);
  coverage(s, ctx).gaps.forEach((g) =>
    gaps.addRow([
      accountLabel(g.accountId, s),
      dateLabel(g.from),
      dateLabel(g.to),
      "Sem extrato importado para estas datas",
    ]),
  );
  if (coverage(s, ctx).complete)
    gaps.addRow([
      "Contas selecionadas",
      dateLabel(ctx.from),
      dateLabel(ctx.to),
      "Cobertas pelos extratos importados",
    ]);
  for (const w of wb.worksheets) {
    w.views = [{ state: "frozen", ySplit: 1 }];
    w.getRow(1).font = { bold: true, color: { argb: "FFFFFFFF" } };
    w.getRow(1).fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FF294E65" },
    };
    if (w !== sheet)
      w.columns.forEach((c) => {
        c.width = 45;
      });
  }
  return {
    blob: new Blob([new Uint8Array(await wb.xlsx.writeBuffer())], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }),
    name: `${file}.xlsx`,
  };
}
export async function exportReport(s: FinanceState, ctx: Context) {
  const wb = new ExcelJS.Workbook();
  const sheet = wb.addWorksheet("Resumo mensal");
  sheet.addRow([
    "Período",
    "Saldo inicial dos extratos",
    "Entradas externas",
    "Saídas externas",
    "Transferências recebidas",
    "Transferências enviadas",
    "Variação do saldo",
    "Saldo calculado",
    "Saldo final dos extratos",
    "Cobertura",
  ]);
  for (const month of monthContexts(ctx)) {
    const p = position(s, month),
      t = p.totals;
    sheet.addRow([
      `${dateLabel(month.from)} a ${dateLabel(month.to)}`,
      p.opening === null ? "Não disponível" : p.opening / 100,
      t.externalIn / 100,
      t.externalOut / 100,
      t.transferIn / 100,
      t.transferOut / 100,
      t.net / 100,
      p.calculated === null ? "Não calculável" : p.calculated / 100,
      p.closing === null ? "Não disponível" : p.closing / 100,
      p.complete ? "Coberto" : "Parcial",
    ]);
  }
  const info = wb.addWorksheet("Limites");
  info.addRows([
    ["Escopo", companyName(ctx.companyId, s)],
    [
      "Contas",
      ctx.accountIds.length
        ? ctx.accountIds.map((id) => accountLabel(id, s)).join("; ")
        : "Todas as contas cadastradas",
    ],
    [
      "Dados",
      "Somente extratos importados. Entradas não equivalem a receitas contábeis, e variação não é lucro.",
    ],
    [
      "Correções",
      "Saldos originais preservados; saldo calculado reflete correções dentro de cada período.",
    ],
  ]);
  for (const w of wb.worksheets) {
    w.views = [{ state: "frozen", ySplit: 1 }];
    w.columns.forEach((c) => {
      c.width = 27;
    });
    w.getRow(1).font = { bold: true };
  }
  return {
    blob: new Blob([new Uint8Array(await wb.xlsx.writeBuffer())], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }),
    name: `${ctx.companyId}_resumo_${ctx.from}_${ctx.to}.xlsx`,
  };
}
