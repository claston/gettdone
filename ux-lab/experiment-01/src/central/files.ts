import { jsPDF } from "jspdf";
import JSZip from "jszip";
import ExcelJS from "exceljs";
import { download } from "../files";
import type { Document as PreviewDocument } from "../data";
import {
  companyName,
  type Source,
  type CentralState,
  type Movement,
} from "./model";
export { download };
const escapeXml = (text: string) =>
  text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
export function sourceText(source: Source) {
  if (source.format === "CSV") {
    const headings = [
      ...new Set(source.lines.flatMap((l) => Object.keys(l.fields))),
    ];
    const csv = (text: string) => `"${text.replaceAll('"', '""')}"`;
    return (
      "\ufeff" +
      [
        headings.map(csv).join(";"),
        ...source.lines.map((l) =>
          headings.map((key) => csv(l.fields[key] ?? "")).join(";"),
        ),
      ].join("\r\n")
    );
  }
  if (source.format === "OFX")
    return `<?xml version="1.0" encoding="UTF-8"?>\n<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>BRL</CURDEF><BANKTRANLIST>\n${source.lines.map((l) => `  <STMTTRN><DTPOSTED>${l.fields.Data.replaceAll("-", "")}</DTPOSTED><TRNAMT>${(Number(l.fields["Valor em centavos"]) / 100).toFixed(2)}</TRNAMT><FITID>${escapeXml(l.id)}</FITID><MEMO>${escapeXml(l.fields.Descrição)}</MEMO></STMTTRN>`).join("\n")}\n</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
  return `<?xml version="1.0" encoding="UTF-8"?>\n<documento demonstracao="true">\n  <arquivo>${escapeXml(source.name)}</arquivo>\n${source.lines
    .map(
      (l) =>
        `  <informacao referencia="${escapeXml(l.label)}">\n${Object.entries(
          l.fields,
        )
          .map(
            ([k, v]) =>
              `    <campo nome="${escapeXml(k)}">${escapeXml(v)}</campo>`,
          )
          .join("\n")}\n  </informacao>`,
    )
    .join("\n")}\n</documento>`;
}
export const sourcePage = (source: Source, lineId: string) =>
  Math.floor(
    Math.max(
      0,
      source.lines.findIndex((l) => l.id === lineId),
    ) / 3,
  ) + 1;
const pdfCache = new Map<string, Uint8Array>();
export function sourcePdf(source: Source) {
  if (pdfCache.has(source.id)) return pdfCache.get(source.id)!;
  const pdf = new jsPDF();
  source.lines.forEach((line, index) => {
    if (index && index % 3 === 0) pdf.addPage();
    if (index % 3 === 0) {
      pdf.setFillColor(35, 67, 69).rect(0, 0, 210, 31, "F");
      pdf
        .setTextColor(255)
        .setFont("helvetica", "bold")
        .setFontSize(16)
        .text(companyName(source.clientId), 17, 20);
      pdf
        .setTextColor(90)
        .setFont("helvetica", "normal")
        .setFontSize(8)
        .text(
          "DOCUMENTO SINTÉTICO · SEM VALIDADE FINANCEIRA OU FISCAL",
          17,
          41,
        );
      pdf.text(source.name, 17, 49);
      pdf.text(
        `UX Lab · Experimento 02 · Página ${Math.floor(index / 3) + 1}`,
        17,
        283,
      );
    }
    const y = 62 + (index % 3) * 69;
    pdf.setFillColor(239, 244, 244).rect(16, y - 5, 178, 11, "F");
    pdf
      .setTextColor(38, 63, 65)
      .setFont("helvetica", "bold")
      .setFontSize(10)
      .text(line.label, 20, y + 2);
    pdf.setFont("helvetica", "normal").setFontSize(9);
    Object.entries(line.fields)
      .filter(([k]) => k !== "Valor em centavos")
      .forEach(([key, value], n) => {
        pdf.setTextColor(115).text(key, 20, y + 14 + n * 7);
        pdf
          .setTextColor(45)
          .text(pdf.splitTextToSize(value, 121), 65, y + 14 + n * 7);
      });
  });
  const bytes = new Uint8Array(pdf.output("arraybuffer"));
  pdfCache.set(source.id, bytes);
  return bytes;
}
export function asPreview(source: Source): PreviewDocument {
  const bytes = sourcePdf(source);
  return {
    id: `central-${source.id}`,
    name: source.name,
    originalData: `data:application/pdf;base64,${btoa(Array.from(bytes, (n) => String.fromCharCode(n)).join(""))}`,
    kind: "",
    clientId: source.clientId,
    month: source.month,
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
    originalClientId: source.clientId,
    originalMonth: source.month,
    originalKind: "",
    note: "",
  };
}
function styleWorkbook(workbook: ExcelJS.Workbook) {
  workbook.creator = "OFX Simples UX Lab — demonstração";
  for (const sheet of workbook.worksheets) {
    sheet.getRow(1).font = { bold: true, color: { argb: "FFFFFFFF" } };
    sheet.getRow(1).fill = {
      type: "pattern",
      pattern: "solid",
      fgColor: { argb: "FF245C5C" },
    };
    sheet.columns.forEach((c) => {
      c.width = 28;
    });
    sheet.views = [{ state: "frozen", ySplit: 1 }];
  }
}
export async function originalBlob(source: Source) {
  if (source.format === "PDF")
    return new Blob([sourcePdf(source).slice()], { type: "application/pdf" });
  if (source.format === "XLSX") {
    const workbook = new ExcelJS.Workbook();
    const sheet = workbook.addWorksheet("Informações de demonstração");
    const headings = [
      ...new Set(source.lines.flatMap((l) => Object.keys(l.fields))),
    ];
    sheet.addRow(headings);
    source.lines.forEach((l) =>
      sheet.addRow(headings.map((key) => l.fields[key] ?? "")),
    );
    styleWorkbook(workbook);
    return new Blob([new Uint8Array(await workbook.xlsx.writeBuffer())], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
  }
  return new Blob([sourceText(source)], {
    type:
      source.format === "CSV"
        ? "text/csv;charset=utf-8"
        : "application/xml;charset=utf-8",
  });
}
export function movementOfx(rows: Movement[]) {
  const dates = rows.map((m) => m.date).sort();
  return `<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><DTSERVER>20261129120000</DTSERVER><LANGUAGE>POR</LANGUAGE></SONRS></SIGNONMSGSRSV1><BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>000</BANKID><ACCTID>${escapeXml(rows[0].account)}</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM><BANKTRANLIST><DTSTART>${dates[0].replaceAll("-", "")}120000</DTSTART><DTEND>${dates.at(-1)!.replaceAll("-", "")}120000</DTEND>\n${rows.map((m) => `<STMTTRN><TRNTYPE>${m.nature === "transfer" ? "XFER" : m.amount < 0 ? "DEBIT" : "CREDIT"}</TRNTYPE><DTPOSTED>${m.date.replaceAll("-", "")}120000</DTPOSTED><TRNAMT>${(m.amount / 100).toFixed(2)}</TRNAMT><FITID>${escapeXml(m.id)}</FITID><MEMO>${escapeXml(m.description)}</MEMO></STMTTRN>`).join("\n")}\n</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
}
export function exportSelection(s: CentralState, ids: string[]) {
  const movements = s.movements.filter((m) => ids.includes(m.id) && m.reviewed);
  const documents = s.documents.filter(
    (d) =>
      ids.includes(d.id) &&
      d.reviewed &&
      d.clientId &&
      d.month &&
      d.duplicate !== "copy",
  );
  const included = new Set([
    ...movements.map((m) => m.id),
    ...documents.map((d) => d.id),
  ]);
  const relations = s.relations.filter(
    (r) =>
      r.status === "confirmed" &&
      (included.has(r.movementId) ||
        included.has(r.documentId ?? "") ||
        included.has(r.targetMovementId ?? "")),
  );
  return {
    movements,
    documents,
    relations,
    excluded: ids.filter((id) => !included.has(id)),
  };
}
export async function centralExport(
  s: CentralState,
  ids: string[],
  format: "xlsx" | "ofx" | "zip",
): Promise<{ blob: Blob; name: string }> {
  const { movements, documents, relations } = exportSelection(s, ids);
  if (format === "ofx") {
    const groups = new Map<string, Movement[]>();
    for (const row of movements) {
      const key = `${row.clientId}/${row.account}`;
      groups.set(key, [...(groups.get(key) ?? []), row]);
    }
    if (!groups.size)
      throw new Error(
        "Selecione ao menos uma movimentação revisada para exportar OFX.",
      );
    if (groups.size === 1)
      return {
        blob: new Blob([movementOfx(movements)], { type: "application/x-ofx" }),
        name: "movimentacoes-demonstracao.ofx",
      };
    const zip = new JSZip();
    groups.forEach((rows) =>
      zip.file(
        `${companyName(rows[0].clientId)}/${rows[0].account.replace(/[<>:"/\\|?*]/g, "-")}.ofx`,
        movementOfx(rows),
      ),
    );
    return {
      blob: await zip.generateAsync({ type: "blob" }),
      name: "contas-ofx-demonstracao.zip",
    };
  }
  if (format === "zip") {
    const sourceIds = new Set([
      ...movements.map((m) => m.sourceId),
      ...documents.map((d) => d.sourceId),
    ]);
    relations.forEach((r) => {
      const doc = s.documents.find((d) => d.id === r.documentId);
      const move = s.movements.find((m) => m.id === r.movementId);
      const other = s.movements.find((m) => m.id === r.targetMovementId);
      [doc, move, other].forEach((e) => {
        if (e) sourceIds.add(e.sourceId);
      });
    });
    const zip = new JSZip();
    for (const source of s.sources.filter((source) => sourceIds.has(source.id)))
      zip.file(
        `${companyName(source.clientId)}/${source.month}/${source.name}`,
        await (await originalBlob(source)).arrayBuffer(),
      );
    zip.file(
      "LEIA-ME.txt",
      "Dados fictícios do UX Lab. Originais dos itens revisados selecionados e de suas relações confirmadas. Os arquivos integrais podem conter outros lançamentos além da seleção. Não comprova recebimento completo do mês nem conciliação.",
    );
    return {
      blob: await zip.generateAsync({ type: "blob" }),
      name: "origens-demonstracao.zip",
    };
  }
  const workbook = new ExcelJS.Workbook();
  const table = workbook.addWorksheet("Movimentações revisadas");
  table.addRow([
    "Referência",
    "Cliente",
    "Data",
    "Conta",
    "Descrição",
    "Valor (R$)",
    "Natureza informada",
    "Arquivo de origem",
    "Trecho",
    "Revisão",
  ]);
  movements.forEach((m) =>
    table.addRow([
      m.id,
      companyName(m.clientId),
      m.date,
      m.account,
      m.description,
      m.amount / 100,
      m.nature === "unknown"
        ? "Não identificada"
        : m.nature === "transfer"
          ? "Transferência entre contas"
          : m.nature === "payment"
            ? "Pagamento"
            : m.nature === "receipt"
              ? "Recebimento"
              : "Outra natureza",
      s.sources.find((source) => source.id === m.sourceId)?.name,
      m.lineId,
      "Campos revisados; não equivale a conciliação",
    ]),
  );
  const fiscal = workbook.addWorksheet("Documentos revisados");
  fiscal.addRow([
    "Referência",
    "Cliente",
    "Tipo",
    "Fornecedor",
    "Data",
    "Valor (R$)",
    "Taxa no relatório (R$)",
    "Arquivo de origem",
  ]);
  documents.forEach((d) =>
    fiscal.addRow([
      d.id,
      companyName(d.clientId),
      d.type,
      d.supplier,
      d.date,
      d.amount / 100,
      d.fee !== undefined ? d.fee / 100 : null,
      s.sources.find((source) => source.id === d.sourceId)?.name,
    ]),
  );
  const links = workbook.addWorksheet("Relações confirmadas");
  links.addRow([
    "Movimentação",
    "Informação relacionada",
    "Documento ou outra movimentação",
    "Tipo de relação",
    "Valor relacionado à nota (R$)",
    "Situação",
    "Origem relacionada",
  ]);
  relations.forEach((r) => {
    const d = s.documents.find((d) => d.id === r.documentId);
    const m = s.movements.find((m) => m.id === r.targetMovementId);
    links.addRow([
      r.movementId,
      r.documentId ?? r.targetMovementId,
      d?.name ?? m?.description,
      r.type,
      r.type === "invoice" ? r.allocation / 100 : null,
      "Confirmação humana",
      s.sources.find((source) => source.id === (d?.sourceId ?? m?.sourceId))
        ?.name,
    ]);
  });
  styleWorkbook(workbook);
  return {
    blob: new Blob([new Uint8Array(await workbook.xlsx.writeBuffer())], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }),
    name: "informacoes-revisadas-demonstracao.xlsx",
  };
}
