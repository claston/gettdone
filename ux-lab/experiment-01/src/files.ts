import { jsPDF } from "jspdf";
import JSZip from "jszip";
import ExcelJS from "exceljs";
import {
  clientName,
  kindNames,
  money,
  monthName,
  type Document,
  type Format,
} from "./data";

export function pdfBytes(doc: Document): Uint8Array {
  if (doc.originalData) {
    const base64 = doc.originalData.split(",")[1];
    return Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  }
  const pdf = new jsPDF();
  const statement = doc.originalKind === "statement";
  pdf.setFillColor(32, 57, 49).rect(0, 0, 210, 34, "F");
  pdf.setTextColor(255).setFontSize(19).setFont("helvetica", "bold");
  pdf.text(statement ? doc.bank : kindNames[doc.originalKind], 18, 22);
  pdf.setTextColor(35, 43, 52).setFontSize(10).setFont("helvetica", "normal");
  pdf.text("DOCUMENTO FICTÍCIO · SEM VALIDADE FINANCEIRA OU FISCAL", 18, 45);
  pdf
    .setFontSize(18)
    .setFont("helvetica", "bold")
    .text(clientName(doc.originalClientId), 18, 62);
  pdf.setFontSize(11).setFont("helvetica", "normal");
  pdf.text(`Período: ${monthName(doc.originalMonth)}`, 18, 74);
  if (statement) {
    pdf.text(`Agência: 0001  |  Conta: ${doc.account}`, 18, 82);
    pdf.text(`Saldo inicial: ${money(doc.opening)}`, 18, 98);
    pdf.setFillColor(238, 241, 239).rect(18, 108, 174, 12, "F");
    pdf
      .setFont("helvetica", "bold")
      .text("Data", 21, 116)
      .text("Descrição", 48, 116)
      .text("Valor (R$)", 168, 116);
    pdf.setFont("helvetica", "normal").setFontSize(10);
    doc.originalTransactions.forEach((tx, i) => {
      const y = 132 + i * 15;
      pdf.text(tx.date.split("-").reverse().join("/"), 21, y);
      pdf.text(tx.description, 48, y);
      pdf.text(money(tx.amount).replace("R$", "").trim(), 188, y, {
        align: "right",
      });
      pdf.setDrawColor(226).line(18, y + 5, 192, y + 5);
    });
    pdf
      .setFont("helvetica", "bold")
      .setFontSize(12)
      .text(`Saldo final: ${money(doc.closing)}`, 192, 236, { align: "right" });
  } else {
    pdf.setDrawColor(220).line(18, 88, 192, 88);
    pdf.text(
      doc.originalKind === "receipt"
        ? "Pagamento efetuado"
        : "Nota fiscal de serviços · demonstração",
      18,
      103,
    );
    pdf.text(`Favorecido / fornecedor: ${doc.supplier}`, 18, 118);
    pdf.text(
      `Data: 15/${doc.originalMonth.slice(5)}/${doc.originalMonth.slice(0, 4)}`,
      18,
      132,
    );
    pdf.text("Descrição: materiais e serviços para o escritório", 18, 146);
    pdf
      .setFontSize(20)
      .setFont("helvetica", "bold")
      .text(money(doc.total), 18, 174);
    pdf
      .setFontSize(10)
      .setFont("helvetica", "normal")
      .text("Dados sintéticos criados exclusivamente para o UX Lab.", 18, 196);
  }
  pdf
    .setFontSize(9)
    .setTextColor(110)
    .text("OFX Simples · UX Lab · Documento de demonstração", 18, 280);
  pdf.text("Página 1 de 1", 192, 280, { align: "right" });
  return new Uint8Array(pdf.output("arraybuffer"));
}

const xml = (s: string) =>
  s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
export function ofxText(doc: Document): string {
  const dates = doc.transactions.map((t) => t.date.replaceAll("-", "")).sort();
  const rows = doc.transactions
    .map(
      (t) =>
        `<STMTTRN><TRNTYPE>${t.amount < 0 ? "DEBIT" : "CREDIT"}</TRNTYPE><DTPOSTED>${t.date.replaceAll("-", "")}120000</DTPOSTED><TRNAMT>${(t.amount / 100).toFixed(2)}</TRNAMT><FITID>${xml(`${doc.id}-${t.id}`)}</FITID><MEMO>${xml(t.description)}</MEMO></STMTTRN>`,
    )
    .join("\n");
  return `<?xml version="1.0" encoding="UTF-8"?>\n<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><DTSERVER>20261129120000</DTSERVER><LANGUAGE>POR</LANGUAGE></SONRS></SIGNONMSGSRSV1><BANKMSGSRSV1><STMTTRNRS><TRNUID>1</TRNUID><STATUS><CODE>0</CODE><SEVERITY>INFO</SEVERITY></STATUS><STMTRS><CURDEF>BRL</CURDEF><BANKACCTFROM><BANKID>000</BANKID><ACCTID>${xml(doc.account)}</ACCTID><ACCTTYPE>CHECKING</ACCTTYPE></BANKACCTFROM><BANKTRANLIST><DTSTART>${dates[0]}120000</DTSTART><DTEND>${dates.at(-1)}120000</DTEND>${rows}</BANKTRANLIST><LEDGERBAL><BALAMT>${(doc.closing / 100).toFixed(2)}</BALAMT><DTASOF>${dates.at(-1)}120000</DTASOF></LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>`;
}
export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
export async function exportFiles(docs: Document[], format: Format) {
  if (format === "excel") {
    const workbook = new ExcelJS.Workbook();
    workbook.creator = "OFX Simples UX Lab — dados fictícios";
    const inventory = workbook.addWorksheet("Documentos conferidos");
    inventory.addRow([
      "Documento",
      "Cliente",
      "Mês",
      "Tipo",
      "Conta",
      "Valor do documento (R$)",
      "Observação",
    ]);
    docs.forEach((d) =>
      inventory.addRow([
        d.name,
        clientName(d.clientId),
        d.month,
        kindNames[d.kind],
        d.account,
        d.kind === "statement" || d.uploaded ? null : d.total / 100,
        d.uploaded
          ? `${d.note} Valor não extraído neste protótipo; consulte o original.`.trim()
          : d.note,
      ]),
    );
    const movements = workbook.addWorksheet("Lançamentos bancários");
    movements.addRow([
      "Documento",
      "Cliente",
      "Mês",
      "Conta",
      "Data",
      "Descrição",
      "Valor (R$)",
      "Página original",
    ]);
    docs.forEach((d) =>
      d.transactions.forEach((t) =>
        movements.addRow([
          d.name,
          clientName(d.clientId),
          d.month,
          d.account,
          t.date,
          t.description,
          t.amount / 100,
          t.page,
        ]),
      ),
    );
    for (const sheet of [inventory, movements]) {
      sheet.getRow(1).font = { bold: true, color: { argb: "FFFFFFFF" } };
      sheet.getRow(1).fill = {
        type: "pattern",
        pattern: "solid",
        fgColor: { argb: "FF344F43" },
      };
      sheet.columns.forEach((col, index) => {
        col.width = index === 0 ? 50 : 25;
      });
      sheet.views = [{ state: "frozen", ySplit: 1 }];
    }
    const buffer = await workbook.xlsx.writeBuffer();
    download(
      new Blob([new Uint8Array(buffer)], {
        type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      }),
      "ofx-simples-demonstracao.xlsx",
    );
    return;
  }
  if (format === "ofx" && docs.length === 1) {
    download(
      new Blob([ofxText(docs[0])], { type: "application/x-ofx" }),
      `${docs[0].name.replace(/\.pdf$/i, "")}.ofx`,
    );
    return;
  }
  const zip = new JSZip();
  docs.forEach((d) => {
    const folder = `${clientName(d.clientId)}/${d.month}/${d.account || kindNames[d.kind]}`;
    const name = `${d.id}_${d.name.replace(/[<>:"/\\|?*]/g, "-")}`;
    zip.file(
      `${folder}/${format === "ofx" ? name.replace(/\.pdf$/i, ".ofx") : name}`,
      format === "ofx" ? ofxText(d) : pdfBytes(d),
    );
  });
  zip.file(
    "LEIA-ME.txt",
    "OFX Simples — UX Lab\nDados fictícios. Sem validade financeira ou fiscal.\nInclui somente os documentos selecionados e conferidos. A seleção não comprova que todos os documentos do mês foram recebidos.\nConferência documental não equivale a conciliação contábil.\n",
  );
  download(
    await zip.generateAsync({ type: "blob" }),
    format === "ofx"
      ? "extratos-ofx-demonstracao.zip"
      : "documentos-demonstracao.zip",
  );
}
