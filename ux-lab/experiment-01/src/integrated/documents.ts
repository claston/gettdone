import { jsPDF } from "jspdf";
import ExcelJS from "exceljs";
import JSZip from "jszip";
import type { Document } from "../data";
import * as e1Files from "../finance/files";
import { statements as e1Sources } from "../finance/model";
import {
  sourceTemplates,
  originalRows,
  preparationRows,
  preparationDifference,
  companyName,
  accountLabel,
  money,
  dateLabel,
  totals,
  examples,
  supportFiles,
  type FinanceState,
  type LabFile,
} from "./model";

const cache = new Map<string, Uint8Array>();
const toData = (bytes: Uint8Array) =>
  `data:application/pdf;base64,${btoa(Array.from(bytes, (b) => String.fromCharCode(b)).join(""))}`;
export function documentPdf(file: LabFile): Uint8Array {
  file =
    [...examples, ...supportFiles].find(
      (f) => f.fingerprint === file.fingerprint,
    ) ?? file;
  if (cache.has(file.fingerprint)) return cache.get(file.fingerprint)!;
  const source = sourceTemplates.find((s) => s.id === file.sourceId);
  if (source && e1Sources.some((s) => s.id === source.id))
    return e1Files.statementPdf(source);
  const pdf = new jsPDF();
  pdf.setCreationDate(new Date("2026-11-30T12:00:00Z"));
  pdf.setFileId(
    Array.from(file.fingerprint, (c) => c.charCodeAt(0).toString(16))
      .join("")
      .slice(0, 32)
      .padEnd(32, "0"),
  );
  const rows = originalRows.filter((r) => r.sourceId === file.sourceId);
  const pages = Math.max(1, Math.ceil(rows.length / 18));
  for (let page = 0; page < pages; page++) {
    if (page) pdf.addPage();
    pdf
      .setFillColor(37, 63, 77)
      .rect(0, 0, 210, 30, "F")
      .setTextColor(255)
      .setFontSize(16)
      .text(source ? "EXTRATO BANCÁRIO" : "DOCUMENTO DE DEMONSTRAÇÃO", 15, 19);
    pdf
      .setTextColor(30)
      .setFontSize(11)
      .text(companyName(file.companyId), 15, 43);
    pdf.setFontSize(10).text(file.name, 15, 52);
    if (source) {
      pdf.text(
        source.id === "aurora-lago-novembro"
          ? "Banco Lago · Conta 9077-2"
          : accountLabel(source.accountId),
        15,
        62,
      );
      pdf.text(`${dateLabel(source.from)} a ${dateLabel(source.to)}`, 15, 72);
      pdf.text(
        `Saldo inicial ${money(source.opening)} | Saldo final ${money(source.closing)}`,
        15,
        82,
      );
      rows.slice(page * 18, (page + 1) * 18).forEach((r, i) => {
        const y = 101 + i * 8;
        pdf
          .setFontSize(8)
          .text(dateLabel(r.date), 15, y)
          .text(pdf.splitTextToSize(r.originalDescription, 110), 42, y)
          .text(money(r.originalAmount), 196, y, { align: "right" });
      });
    } else
      pdf.text(
        pdf.splitTextToSize(
          file.note ?? "Arquivo fictício para organização de documentos.",
          180,
        ),
        15,
        76,
      );
    pdf
      .setFontSize(8)
      .setTextColor(100)
      .text("Dados sintéticos. Sem validade financeira ou fiscal.", 15, 283);
  }
  const bytes = new Uint8Array(pdf.output("arraybuffer"));
  cache.set(file.fingerprint, bytes);
  return bytes;
}
export function originalBlob(file: LabFile): Blob {
  if (file.originalData) {
    const bytes = Uint8Array.from(atob(file.originalData.split(",")[1]), (c) =>
      c.charCodeAt(0),
    );
    return new Blob([bytes], { type: file.mime ?? "application/octet-stream" });
  }
  const source = sourceTemplates.find((s) => s.id === file.sourceId);
  if (source?.format === "OFX") return e1Files.originalFile(source);
  return new Blob([documentPdf(file).slice()], { type: "application/pdf" });
}
export function previewFile(file: LabFile): Document {
  return {
    id: `e2-${file.fingerprint}`,
    name: file.name,
    kind: "statement",
    clientId: file.companyId,
    month: file.month,
    bank: "",
    account: "",
    reviewed: false,
    exported: false,
    opening: 0,
    closing: 0,
    total: 0,
    supplier: "",
    transactions: [],
    originalTransactions: [],
    originalClientId: file.companyId,
    originalMonth: file.month,
    originalKind: "statement",
    note: "",
    originalData: file.originalData ?? toData(documentPdf(file)),
  };
}
export function ofxOriginal(file: LabFile) {
  const source = sourceTemplates.find((s) => s.id === file.sourceId)!;
  return e1Files.statementOfx(source);
}
export async function receiveUploads(
  s: FinanceState,
  uploads: File[],
  mode: "converter" | "documents",
) {
  const state = {
    ...s,
    files: [...s.files],
    documentIds: [...s.documentIds],
    conversionIds: [...s.conversionIds],
  };
  const skipped: string[] = [],
    duplicates: string[] = [],
    added: string[] = [];
  let bytes = state.files.reduce(
    (n, f) => n + (f.originalData?.length ?? 0) * 0.75,
    0,
  );
  for (const file of uploads) {
    if (file.size > 1_000_000 || bytes + file.size > 3_000_000) {
      skipped.push(file.name);
      continue;
    }
    const buffer = await file.arrayBuffer();
    const fingerprint = Array.from(
      new Uint8Array(await crypto.subtle.digest("SHA-256", buffer)),
      (n) => n.toString(16).padStart(2, "0"),
    ).join("");
    const old = state.files.find((f) => f.fingerprint === fingerprint);
    if (old) {
      duplicates.push(file.name);
      const target = mode === "documents" ? "documentIds" : "conversionIds";
      state[target] = [...new Set([...state[target], old.id])];
      continue;
    }
    const originalData = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(Error("Não foi possível ler o arquivo."));
      reader.readAsDataURL(file);
    });
    const record: LabFile = {
      id: crypto.randomUUID(),
      name: file.name,
      kind: "other",
      companyId: "",
      month: "",
      fingerprint,
      mime: file.type,
      originalData,
    };
    state.files.push(record);
    state[mode === "documents" ? "documentIds" : "conversionIds"].push(
      record.id,
    );
    added.push(record.id);
    bytes += file.size;
  }
  return { state, skipped, duplicates, added };
}
const escapeXml = (s: string) =>
  s.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
export async function convertedDownload(
  s: FinanceState,
  ids: string[],
  format: "csv" | "xlsx" | "ofx",
) {
  const valid = ids.filter((id) => s.preparations[id]);
  if (!valid.length) throw Error("Selecione um extrato com dados extraídos.");
  const zip = new JSZip();
  let single: Blob | undefined,
    singleName = "";
  for (const id of valid) {
    const file = s.files.find((f) => f.id === id)!,
      p = s.preparations[id],
      source = sourceTemplates.find((f) => f.id === p.sourceId)!,
      rows = preparationRows(s, id);
    const heading = [
      "Data",
      "Descrição",
      "Pagador / recebedor",
      "Categoria",
      "Valor (R$)",
      "Referência",
    ];
    const values = rows.map((r) => [
      dateLabel(r.date),
      r.description,
      r.counterparty,
      r.category,
      r.amount / 100,
      r.reference,
    ]);
    let blob: Blob;
    if (format === "xlsx") {
      const book = new ExcelJS.Workbook(),
        sheet = book.addWorksheet("Movimentações");
      sheet.addRows([heading, ...values]);
      sheet.views = [{ state: "frozen", ySplit: 1 }];
      sheet.autoFilter = "A1:F1";
      sheet.columns.forEach((c, i) => {
        c.width = i === 1 ? 54 : 24;
      });
      sheet.getColumn(5).numFmt = "#,##0.00;[Red]-#,##0.00";
      book.addWorksheet("Extrato").addRows([
        ["Arquivo", file.name],
        ["Período", `${dateLabel(source.from)} a ${dateLabel(source.to)}`],
        ["Saldo inicial", source.opening / 100],
        ["Saldo final original", source.closing / 100],
        ["Saldo calculado", (source.opening + totals(rows).net) / 100],
        ["Diferença", preparationDifference(s, id) / 100],
        [
          "Importação",
          s.imported.includes(p.sourceId)
            ? "Já importado"
            : "Conversão independente; não incorporada ao Financeiro",
        ],
        [
          "Limites",
          "Dados fictícios. Documento original preservado. Transferências não são receitas ou despesas contábeis.",
        ],
      ]);
      blob = new Blob([new Uint8Array(await book.xlsx.writeBuffer())], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      });
    } else if (format === "csv") {
      const csv = (v: string | number) =>
        `"${(typeof v === "number" ? v.toFixed(2).replace(".", ",") : /^[=+@-]/.test(v) ? `'${v}` : v).replaceAll('"', '""')}"`;
      blob = new Blob(
        [
          "\ufeff" +
            [heading, ...values].map((r) => r.map(csv).join(";")).join("\r\n"),
        ],
        { type: "text/csv;charset=utf-8" },
      );
    } else {
      const account = s.accounts.find((a) => a.id === p.accountId);
      const text = `<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n<OFX><BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>000</BANKID><ACCTID>${escapeXml(account?.number ?? "NAO_IDENTIFICADA")}</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM><BANKTRANLIST><DTSTART>${source.from.replaceAll("-", "")}</DTSTART><DTEND>${source.to.replaceAll("-", "")}</DTEND>${rows.map((r) => `<STMTTRN><TRNTYPE>${r.transfer ? "XFER" : r.amount > 0 ? "CREDIT" : "DEBIT"}</TRNTYPE><DTPOSTED>${r.date.replaceAll("-", "")}120000</DTPOSTED><TRNAMT>${(r.amount / 100).toFixed(2)}</TRNAMT><FITID>${escapeXml(r.reference)}</FITID><MEMO>${escapeXml(r.description)}</MEMO></STMTTRN>`).join("\n")}</BANKTRANLIST>${preparationDifference(s, id) === 0 ? `<LEDGERBAL><BALAMT>${(source.closing / 100).toFixed(2)}</BALAMT><DTASOF>${source.to.replaceAll("-", "")}235959</DTASOF></LEDGERBAL>` : ""}</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
      blob = new Blob([text], { type: "application/x-ofx" });
    }
    single = blob;
    singleName = `${file.name.replace(/\.[^.]+$/, "")}_convertido.${format}`;
    zip.file(singleName, await blob.arrayBuffer());
  }
  if (valid.length === 1) return { blob: single!, name: singleName };
  zip.file(
    "LEIA-ME.txt",
    "Conversões de demonstração. O download não importa dados no Financeiro. Consulte os avisos de cada resultado antes de utilizá-lo.",
  );
  return {
    blob: await zip.generateAsync({ type: "blob" }),
    name: `conversoes_${valid.length}_${format}.zip`,
  };
}
export const exampleById = (id: string) => examples.find((f) => f.id === id);
