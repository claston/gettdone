import { jsPDF } from "jspdf";
import ExcelJS from "exceljs";
import { download } from "../files";
import type { Document } from "../data";
import {
  accountLabel,
  companyName,
  coverage,
  dateLabel,
  monthContexts,
  money,
  position,
  rawMovements,
  statements,
  totals,
  categoryLabel,
  type Context,
  type FinanceState,
  type Movement,
  type Statement,
} from "./model";
export { download };
const pdfCache = new Map<string, Uint8Array>();
const xml = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
export function statementPdf(source: Statement) {
  if (pdfCache.has(source.id)) return pdfCache.get(source.id)!;
  const pdf = new jsPDF();
  const rows = rawMovements.filter((r) => r.sourceId === source.id);
  for (let offset = 0; offset < rows.length; offset += 18) {
    if (offset) pdf.addPage();
    pdf.setFillColor(30, 56, 74).rect(0, 0, 210, 31, "F");
    pdf
      .setTextColor(255)
      .setFont("helvetica", "bold")
      .setFontSize(16)
      .text("EXTRATO BANCÁRIO · DEMONSTRAÇÃO", 15, 19);
    pdf
      .setTextColor(40)
      .setFontSize(11)
      .text(
        `${companyName(source.companyId)} · ${accountLabel(source.accountId)}`,
        15,
        42,
      );
    pdf
      .setFont("helvetica", "normal")
      .setFontSize(9)
      .text(`${dateLabel(source.from)} a ${dateLabel(source.to)}`, 15, 50);
    pdf.text(
      `Saldo inicial: ${money(source.opening)}     Saldo final: ${money(source.closing)}`,
      15,
      57,
    );
    pdf.setFillColor(239, 242, 245).rect(14, 64, 183, 9, "F");
    pdf.setFontSize(8).setFont("helvetica", "bold");
    pdf.text("DATA", 16, 70);
    pdf.text("DESCRIÇÃO ORIGINAL / REFERÊNCIA", 37, 70);
    pdf.text("VALOR (R$)", 157, 70, { align: "right" });
    pdf.text("SALDO (R$)", 193, 70, { align: "right" });
    rows.slice(offset, offset + 18).forEach((r, i) => {
      const y = 80 + i * 10;
      pdf.setFont("helvetica", "normal").setFontSize(7.5).setTextColor(35);
      pdf.text(dateLabel(r.date).slice(0, 5), 16, y);
      pdf.text(pdf.splitTextToSize(r.originalDescription, 88), 37, y);
      pdf.text(money(r.originalAmount).replace("R$", "").trim(), 157, y, {
        align: "right",
      });
      pdf.text(money(r.balance).replace("R$", "").trim(), 193, y, {
        align: "right",
      });
      pdf.setDrawColor(228).line(15, y + 5, 195, y + 5);
    });
    pdf
      .setFontSize(8)
      .setTextColor(100)
      .text("Dados sintéticos. Sem validade financeira ou fiscal.", 15, 281);
    pdf.text(
      `Página ${offset / 18 + 1} de ${Math.ceil(rows.length / 18)}`,
      195,
      281,
      { align: "right" },
    );
  }
  const bytes = new Uint8Array(pdf.output("arraybuffer"));
  pdfCache.set(source.id, bytes);
  return bytes;
}
export function statementOfx(source: Statement) {
  const rows = rawMovements.filter((r) => r.sourceId === source.id);
  return `<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n<OFX><BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>000</BANKID><ACCTID>${source.accountId}</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM><BANKTRANLIST><DTSTART>${source.from.replaceAll("-", "")}</DTSTART><DTEND>${source.to.replaceAll("-", "")}</DTEND>\n${rows.map((r) => `<STMTTRN><TRNTYPE>${r.transfer ? "XFER" : r.amount > 0 ? "CREDIT" : "DEBIT"}</TRNTYPE><DTPOSTED>${r.date.replaceAll("-", "")}120000</DTPOSTED><TRNAMT>${(r.originalAmount / 100).toFixed(2)}</TRNAMT><FITID>${r.reference}</FITID><MEMO>${xml(r.originalDescription)}</MEMO></STMTTRN>`).join("\n")}\n</BANKTRANLIST><LEDGERBAL><BALAMT>${(source.closing / 100).toFixed(2)}</BALAMT><DTASOF>${source.to.replaceAll("-", "")}235959</DTASOF></LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
}
export const originalFile = (source: Statement) =>
  source.format === "PDF"
    ? new Blob([statementPdf(source).slice()], { type: "application/pdf" })
    : new Blob([statementOfx(source)], { type: "application/x-ofx" });
export function previewDocument(source: Statement): Document {
  const bytes = statementPdf(source);
  return {
    id: `e1-${source.id}`,
    name: source.name,
    kind: "statement",
    clientId: source.companyId,
    month: source.from.slice(0, 7),
    account: source.accountId,
    bank: accountLabel(source.accountId),
    reviewed: true,
    exported: false,
    opening: source.opening,
    closing: source.closing,
    total: 0,
    supplier: "",
    transactions: [],
    originalTransactions: [],
    originalClientId: source.companyId,
    originalMonth: source.from.slice(0, 7),
    originalKind: "statement",
    note: "",
    originalData: `data:application/pdf;base64,${btoa(Array.from(bytes, (n) => String.fromCharCode(n)).join(""))}`,
  };
}
export const pageOf = (source: Statement, id: string) =>
  Math.floor(
    Math.max(
      0,
      rawMovements
        .filter((r) => r.sourceId === source.id)
        .findIndex((r) => r.id === id),
    ) / 18,
  ) + 1;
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
const fields = (r: Movement) => [
  dateLabel(r.date),
  r.description,
  r.originalDescription,
  r.counterparty || "Não identificado",
  categoryLabel(r),
  accountLabel(r.accountId),
  r.amount > 0 ? r.amount / 100 : 0,
  r.amount < 0 ? -r.amount / 100 : 0,
  r.originalAmount / 100,
  r.transfer ? "Sim" : "Não",
  statements.find((s) => s.id === r.sourceId)!.name,
  r.reference,
  r.note,
];
export const tableText = (rows: Movement[]) =>
  [
    headings.join("\t"),
    ...rows.map((r) =>
      fields(r)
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
              ...rows.map((r) => fields(r).map(csv).join(";")),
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
  rows.forEach((r) => sheet.addRow(fields(r)));
  sheet.autoFilter = { from: "A1", to: "M1" };
  sheet.columns.forEach((c, i) => {
    c.width = [1, 2].includes(i) ? 52 : i === 3 ? 30 : 22;
    if ([6, 7, 8].includes(i)) c.numFmt = "#,##0.00;[Red]-#,##0.00";
  });
  const t = totals(rows);
  const scope = wb.addWorksheet("Consulta");
  scope.addRows([
    ["Campo", "Valor"],
    ["Empresa", companyName(ctx.companyId)],
    ["Início", dateLabel(ctx.from)],
    ["Fim", dateLabel(ctx.to)],
    [
      "Contas",
      ctx.accountIds.length
        ? ctx.accountIds.map(accountLabel).join("; ")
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
      accountLabel(g.accountId),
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
    "Variação disponível",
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
    ["Escopo", companyName(ctx.companyId)],
    [
      "Contas",
      ctx.accountIds.length
        ? ctx.accountIds.map(accountLabel).join("; ")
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
