import { jsPDF } from "jspdf";
import ExcelJS from "exceljs";
import { download } from "../files";
import {
  statements,
  rawMovements,
  companyName,
  accountLabel,
  money,
  dateLabel,
} from "../finance/model";
import { statementOfx } from "../finance/files";
import type { Document } from "../data";
import { initialExamples, kindNames, type WorkDocument } from "./model";
export { download };
const cache = new Map<string, string>();
export function originalData(d: WorkDocument): string {
  if (d.originalData) return d.originalData;
  if (cache.has(d.fingerprint)) return cache.get(d.fingerprint)!;
  const source = statements.find((s) => s.id === d.sourceId);
  const originalKind =
    initialExamples.find((x) => x.id === d.id)?.kind ?? d.kind;
  if (source?.format === "OFX")
    return `data:application/x-ofx;base64,${btoa(unescape(encodeURIComponent(statementOfx(source))))}`;
  const pdf = new jsPDF();
  pdf.setCreationDate(new Date("2026-11-30T12:00:00Z"));
  pdf.setFileId("00000000000000000000000000000003");
  const rows = rawMovements.filter((r) => r.sourceId === source?.id);
  const pages = source ? Math.max(1, Math.ceil(rows.length / 18)) : 1;
  for (let p = 0; p < pages; p++) {
    if (p) pdf.addPage();
    pdf.setFillColor(27, 60, 49).rect(0, 0, 210, 32, "F");
    pdf
      .setTextColor(255)
      .setFont("helvetica", "bold")
      .setFontSize(16)
      .text(
        source ? "EXTRATO BANCÁRIO" : kindNames[originalKind].toUpperCase(),
        16,
        21,
      );
    pdf.setTextColor(50).setFontSize(10).setFont("helvetica", "normal");
    pdf.text("DOCUMENTO DE DEMONSTRAÇÃO · SEM VALIDADE FINANCEIRA", 16, 43);
    if (source) {
      pdf.text(
        `${companyName(source.companyId)} | ${accountLabel(source.accountId)}`,
        16,
        53,
      );
      pdf.text(`${dateLabel(source.from)} a ${dateLabel(source.to)}`, 16, 61);
      pdf.text(
        `Saldo inicial: ${money(source.opening)}   Final: ${money(source.closing)}`,
        16,
        69,
      );
      pdf
        .setFontSize(8)
        .text("DATA", 16, 83)
        .text("DESCRIÇÃO", 40, 83)
        .text("VALOR", 190, 83, { align: "right" });
      rows.slice(p * 18, (p + 1) * 18).forEach((r, i) => {
        const y = 94 + i * 9;
        pdf
          .setFontSize(7)
          .text(dateLabel(r.date), 16, y)
          .text(r.originalDescription.slice(0, 64), 40, y)
          .text(money(r.originalAmount), 194, y, { align: "right" });
        pdf.setDrawColor(225).line(16, y + 4, 194, y + 4);
      });
    } else {
      const f = d.originalFields;
      [
        d.name,
        `Participante: ${f.party || "Não informado"}`,
        `Data: ${f.date ? dateLabel(f.date) : "Não informada"}`,
        `Referência: ${f.number || "Não informada"}`,
        ...(f.amount === null ? [] : [`Valor: ${money(f.amount)}`]),
      ].forEach((line, i) => pdf.text(line, 16, 62 + i * 14));
      if (d.id === "contract")
        pdf.text(
          "Locação de espaço comercial. Consulte as condições no documento.",
          16,
          145,
        );
    }
    pdf
      .setFontSize(8)
      .text(`Página ${p + 1} de ${pages}`, 194, 284, { align: "right" });
  }
  const data = pdf.output("datauristring");
  cache.set(d.fingerprint, data);
  return data;
}
export function originalBlob(d: WorkDocument) {
  const data = originalData(d),
    type = data.split(";")[0].slice(5);
  return new Blob(
    [Uint8Array.from(atob(data.split(",")[1]), (c) => c.charCodeAt(0))],
    { type },
  );
}
export function previewDocument(d: WorkDocument): Document {
  return {
    id: `e3-${d.fingerprint}`,
    name: d.name,
    kind: "statement",
    clientId: "",
    month: d.month,
    account: "",
    bank: "",
    reviewed: false,
    exported: false,
    opening: 0,
    closing: 0,
    total: 0,
    supplier: "",
    transactions: [],
    originalTransactions: [],
    originalClientId: "",
    originalMonth: "",
    originalKind: "statement",
    originalData: originalData(d),
    note: "",
  };
}
export async function exportDocument(
  d: WorkDocument,
  format: "csv" | "xlsx" | "ofx",
) {
  const source = statements.find((s) => s.id === d.sourceId);
  const name = d.name.replace(/\.[^.]+$/, "");
  if (format === "ofx") {
    if (!source || !d.rows.length || !d.accountId)
      throw new Error(
        "Este documento não possui movimentos bancários para OFX.",
      );
    const xml = (value: string) =>
      value
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;");
    const close = source.opening + d.rows.reduce((sum, r) => sum + r.amount, 0);
    const content = `<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n<OFX><BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>000</BANKID><ACCTID>${xml(d.accountId)}</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM><BANKTRANLIST><DTSTART>${source.from.replaceAll("-", "")}</DTSTART><DTEND>${source.to.replaceAll("-", "")}</DTEND>${d.rows.map((r) => `<STMTTRN><TRNTYPE>${r.amount < 0 ? "DEBIT" : "CREDIT"}</TRNTYPE><DTPOSTED>${r.date.replaceAll("-", "")}120000</DTPOSTED><TRNAMT>${(r.amount / 100).toFixed(2)}</TRNAMT><FITID>${xml(r.id)}</FITID><MEMO>${xml(r.description)}</MEMO></STMTTRN>`).join("")}</BANKTRANLIST>${close === source.closing ? `<LEDGERBAL><BALAMT>${(source.closing / 100).toFixed(2)}</BALAMT><DTASOF>${source.to.replaceAll("-", "")}235959</DTASOF></LEDGERBAL>` : ""}</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
    download(new Blob([content], { type: "application/x-ofx" }), `${name}.ofx`);
    return;
  }
  const rows: (string | number)[][] = source
    ? [
        ["Data", "Descrição", "Valor", "Arquivo de origem", "Versão"],
        ...d.rows.map((r) => [
          r.date,
          r.description,
          r.amount / 100,
          d.name,
          d.version,
        ]),
      ]
    : [
        ["Campo", "Informação"],
        ["Documento", d.name],
        ["Participante", d.fields.party],
        ["Data", d.fields.date],
        ["Referência", d.fields.number],
        [
          "Valor informado",
          d.fields.amount === null ? "" : d.fields.amount / 100,
        ],
      ];
  if (format === "csv") {
    const escape = (v: string | number) =>
      `"${(typeof v === "number" ? String(v).replace(".", ",") : /^[=+@-]/.test(v) ? `'${v}` : v).replaceAll('"', '""')}"`;
    download(
      new Blob(
        ["\ufeff" + rows.map((row) => row.map(escape).join(";")).join("\r\n")],
        { type: "text/csv;charset=utf-8" },
      ),
      `${name}.csv`,
    );
  } else {
    const wb = new ExcelJS.Workbook();
    const sheet = wb.addWorksheet("Dados conferidos");
    sheet.addRows(rows);
    sheet.columns.forEach((c) => (c.width = 28));
    wb.addWorksheet("Origem").addRows([
      ["Documento", d.name],
      ["Versão", d.version],
      ["Conferido", d.reviewedVersion === d.version ? "Sim" : "Não"],
      ["Uso", "Demonstração; cobertura limitada aos documentos recebidos."],
    ]);
    download(
      new Blob([await wb.xlsx.writeBuffer()], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      }),
      `${name}.xlsx`,
    );
  }
}
