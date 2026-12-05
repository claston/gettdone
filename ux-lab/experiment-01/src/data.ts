export type Kind = "statement" | "receipt" | "invoice" | "";
export type Variant = "a" | "b" | "c";
export type Format = "ofx" | "excel" | "zip";
export type Transaction = {
  id: string;
  date: string;
  description: string;
  amount: number;
  amountText?: string;
  page: number;
};
export type Document = {
  id: string;
  name: string;
  kind: Kind;
  clientId: string;
  month: string;
  account: string;
  bank: string;
  reviewed: boolean;
  exported: boolean;
  opening: number;
  closing: number;
  total: number;
  supplier: string;
  transactions: Transaction[];
  originalTransactions: Transaction[];
  originalClientId: string;
  originalMonth: string;
  originalKind: Kind;
  originalData?: string;
  uploaded?: boolean;
  note: string;
};
export const clients = [
  {
    id: "c1",
    name: "Café Aurora",
    slug: "cafe-aurora",
    initials: "CA",
    sector: "Cafeteria e alimentos",
    color: "#d8e6dc",
  },
  {
    id: "c2",
    name: "Estúdio Forma",
    slug: "estudio-forma",
    initials: "EF",
    sector: "Arquitetura e design",
    color: "#e6dff1",
  },
  {
    id: "c3",
    name: "Flora Botânica",
    slug: "flora-botanica",
    initials: "FB",
    sector: "Floricultura",
    color: "#e0ead5",
  },
  {
    id: "c4",
    name: "Órbita Tecnologia",
    slug: "orbita-tecnologia",
    initials: "OT",
    sector: "Serviços de tecnologia",
    color: "#dce6f8",
  },
  {
    id: "c5",
    name: "Clínica Horizonte",
    slug: "clinica-horizonte",
    initials: "CH",
    sector: "Saúde e bem-estar",
    color: "#d6eae8",
  },
  {
    id: "c6",
    name: "Casa do Grão",
    slug: "casa-do-grao",
    initials: "CG",
    sector: "Comércio de alimentos",
    color: "#efe3d5",
  },
  {
    id: "c7",
    name: "Oficina Nexo",
    slug: "oficina-nexo",
    initials: "ON",
    sector: "Manutenção automotiva",
    color: "#e1e3e8",
  },
  {
    id: "c8",
    name: "Lume Livraria",
    slug: "lume-livraria",
    initials: "LL",
    sector: "Livros e papelaria",
    color: "#f0dfe5",
  },
];
export const months = ["2026-11", "2026-10", "2026-09"];
export const kindNames: Record<Kind, string> = {
  statement: "Extrato bancário",
  receipt: "Comprovante",
  invoice: "Nota fiscal",
  "": "Tipo não identificado",
};
export const money = (amount: number) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(
    amount / 100,
  );
export const clientName = (id: string) =>
  clients.find((c) => c.id === id)?.name ?? "Cliente não identificado";
export const monthName = (month: string, short = false) =>
  month
    ? new Intl.DateTimeFormat("pt-BR", {
        month: short ? "short" : "long",
        year: "numeric",
        timeZone: "UTC",
      }).format(new Date(`${month}-15T12:00:00Z`))
    : "Mês não identificado";
export const discrepancy = (doc: Document) =>
  doc.kind === "statement" && doc.transactions.length
    ? doc.opening +
      doc.transactions.reduce((sum, t) => sum + t.amount, 0) -
      doc.closing
    : 0;
export const needsIdentity = (doc: Document) =>
  !doc.clientId || !doc.month || !doc.kind;
export const canConfirm = (doc: Document) =>
  !needsIdentity(doc) &&
  discrepancy(doc) === 0 &&
  (doc.kind !== "statement" || doc.transactions.length > 0) &&
  doc.transactions.every(
    (t) => t.description.trim() && t.date && Number.isFinite(t.amount),
  );
export const pendingReason = (doc: Document) =>
  !doc.clientId
    ? "Identificar cliente"
    : !doc.month
      ? "Identificar mês"
      : !doc.kind
        ? "Identificar documento"
        : discrepancy(doc)
          ? "Conferir diferença"
          : doc.reviewed
            ? "Conferido"
            : "Conferir documento";

export function createSeed(): Document[] {
  return Array.from({ length: 54 }, (_, i) => {
    const kind: Kind = i < 24 ? "statement" : i < 42 ? "receipt" : "invoice";
    const c = clients[kind === "statement" ? Math.floor(i / 3) : (i - 24) % 8];
    const month =
      kind === "statement"
        ? i % 3 === 2
          ? "2026-10"
          : "2026-11"
        : months[Math.floor((i - 24) / 8) % 3];
    const secondAccount = kind === "statement" && i % 3 === 1;
    const tx: Transaction[] =
      kind === "statement"
        ? [
            {
              id: `t${i}-1`,
              date: `${month}-03`,
              description: "Recebimento de vendas",
              amount: 284000 + i * 1200,
              page: 1,
            },
            {
              id: `t${i}-2`,
              date: `${month}-05`,
              description: "Pagamento a fornecedor",
              amount: -132000,
              page: 1,
            },
            {
              id: `t${i}-3`,
              date: `${month}-08`,
              description: "Pagamento de energia elétrica",
              amount: -48590,
              page: 1,
            },
            {
              id: `t${i}-4`,
              date: `${month}-12`,
              description: "Recebimento via Pix",
              amount: 96000,
              page: 1,
            },
            {
              id: `t${i}-5`,
              date: `${month}-15`,
              description: "Tarifa de manutenção",
              amount: -4900,
              page: 1,
            },
            {
              id: `t${i}-6`,
              date: `${month}-20`,
              description: "Pagamento de aluguel",
              amount: -185000,
              page: 1,
            },
          ]
        : [];
    const source = structuredClone(tx);
    const opening = 453250 + i * 10000;
    const closing = opening + source.reduce((s, t) => s + t.amount, 0);
    if (i === 0 || i === 7) tx[2].amount += 12500;
    const unidentified = [8, 26, 46].includes(i);
    const noMonth = [12, 29, 44, 50].includes(i);
    const name =
      kind === "statement"
        ? `${c.slug}_extrato_${month}${secondAccount ? "-conta-2" : ""}.pdf`
        : `${c.slug}_${kind === "receipt" ? "comprovante" : "nf"}_${month}_${String(i + 1).padStart(3, "0")}.pdf`;
    return {
      id: `d${i + 1}`,
      name,
      kind,
      clientId: unidentified ? "" : c.id,
      month: noMonth ? "" : month,
      account:
        kind === "statement"
          ? `${secondAccount ? "2048" : "1086"}-${Math.floor(i / 3) + 1}`
          : "",
      bank:
        kind === "statement"
          ? secondAccount
            ? "Banco Vértice"
            : "Banco Jardim"
          : "",
      reviewed:
        !unidentified &&
        !noMonth &&
        i !== 0 &&
        i !== 7 &&
        (i % 3 === 2 || i % 5 === 4),
      exported: false,
      opening,
      closing,
      total: kind === "statement" ? 0 : 18590 + i * 1570,
      supplier:
        kind === "receipt"
          ? "Papelaria Ponto & Linha"
          : "Ateliê de Serviços Ltda.",
      transactions: tx,
      originalTransactions: source,
      originalClientId: c.id,
      originalMonth: month,
      originalKind: kind,
      note: "",
    };
  });
}

const normalize = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[_\s]+/g, "-");
export function inferFile(name: string): {
  clientId: string;
  kind: Kind;
  month: string;
} {
  const normalized = normalize(name);
  return {
    clientId: clients.find((c) => normalized.includes(c.slug))?.id ?? "",
    kind: /extrato/.test(normalized)
      ? "statement"
      : /comprovante/.test(normalized)
        ? "receipt"
        : /(^|-)nf(-|\.)|nota-fiscal/.test(normalized)
          ? "invoice"
          : "",
    month: name.match(/2026-(09|10|11)/)?.[0] ?? "",
  };
}

export function demoUploads(): Document[] {
  const seed = createSeed();
  return [
    {
      ...seed[2],
      id: crypto.randomUUID(),
      name: "cafe-aurora_extrato_2026-10_novo.pdf",
      reviewed: false,
    },
    {
      ...seed[43],
      id: crypto.randomUUID(),
      name: "estudio-forma_nf_2026-09_nova.pdf",
      clientId: "c2",
      originalClientId: "c2",
      month: "2026-09",
      originalMonth: "2026-09",
      reviewed: false,
    },
    {
      ...seed[25],
      id: crypto.randomUUID(),
      name: "documento_sem_identificacao.pdf",
      clientId: "",
      month: "",
      kind: "" as Kind,
      reviewed: false,
    },
  ];
}
export function prepareExport(docs: Document[], format: Format) {
  const included = docs.filter(
    (d) =>
      d.reviewed &&
      canConfirm(d) &&
      (format !== "ofx" || d.kind === "statement"),
  );
  return {
    included,
    excluded: docs.filter((d) => !included.some((item) => item.id === d.id)),
  };
}
export const STORAGE_KEY = "ofx-ux-lab-01-v1";
export type ViewState = {
  client: string;
  month: string;
  search: string;
  tab: string;
  reviewId: string;
  queue: string[];
  selection: string[];
  step: string;
};
export const freshView = (v: Variant): ViewState => ({
  client: "",
  month: v === "c" ? "2026-11" : "",
  search: "",
  tab: "pending",
  reviewId: "",
  queue: [],
  selection: [],
  step: "documents",
});
export type LabState = { docs: Document[]; views: Record<Variant, ViewState> };
export const freshState = (): LabState => ({
  docs: createSeed(),
  views: { a: freshView("a"), b: freshView("b"), c: freshView("c") },
});
