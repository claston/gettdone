import { clients as labClients, money, monthName } from "../data";
export { money, monthName };
export const companies = labClients.slice(0, 4);
export const companyName = (id: string) =>
  companies.find((c) => c.id === id)?.name ?? "Cliente não identificado";
export const periods = ["2026-11", "2026-10"];
export type Nature = "unknown" | "payment" | "receipt" | "transfer" | "other";
export const natureNames: Record<Nature, string> = {
  unknown: "Ainda não identificada",
  payment: "Pagamento a fornecedor",
  receipt: "Recebimento de venda",
  transfer: "Transferência entre contas",
  other: "Outra natureza informada",
};
export type Source = {
  id: string;
  name: string;
  format: "PDF" | "XML" | "OFX" | "CSV" | "XLSX";
  clientId: string;
  month: string;
  lines: { id: string; label: string; fields: Record<string, string> }[];
};
export type Movement = {
  id: string;
  clientId: string;
  month: string;
  account: string;
  date: string;
  description: string;
  counterparty: string;
  amount: number;
  extractedAmount: number;
  reference: string;
  sourceId: string;
  lineId: string;
  nature: Nature;
  reviewed: boolean;
  note: string;
};
export type FinancialDoc = {
  id: string;
  name: string;
  type: "invoice" | "receipt" | "report";
  clientId: string;
  month: string;
  date: string;
  supplier: string;
  amount: number;
  fee?: number;
  reference: string;
  sourceId: string;
  lineId: string;
  reviewed: boolean;
  duplicate?: "suspected" | "distinct" | "copy";
  following?: boolean;
  note: string;
};
export type Relation = {
  id: string;
  movementId: string;
  documentId?: string;
  targetMovementId?: string;
  type: "invoice" | "support" | "transfer";
  allocation: number;
  status: "suggested" | "confirmed" | "rejected";
  explanation: string;
  evidence: string[];
  weak?: boolean;
  priorNatures?: Nature[];
};
export type Entity = { kind: "movement" | "document"; id: string };
export type HistoryEntry = {
  id: string;
  time: string;
  title: string;
  detail: string;
  keys: string[];
  before?: Movement;
  beforeRelation?: Relation;
  reverted?: boolean;
};
export type ImportResult = {
  added: string[];
  duplicates: string[];
  movements: number;
  fiscal: number;
  otherDocuments: number;
  suggestions: number;
  attention: number;
};
export type CentralState = {
  movements: Movement[];
  documents: FinancialDoc[];
  sources: Source[];
  relations: Relation[];
  history: HistoryEntry[];
  view: "work" | "clients" | "received" | "converter";
  client: string;
  month: string;
  account: string;
  search: string;
  tab: "movements" | "documents" | "attention";
  selected: Entity | null;
  trail: Entity[];
  queue: Entity[];
  selection: string[];
  lastImport: ImportResult | null;
  converterReady: boolean;
};
export const CENTRAL_KEY = "ofx-ux-lab-d-v1";
const movement = (
  id: string,
  clientId: string,
  amount: number,
  description: string,
  date: string,
  account: string,
  sourceId: string,
  reference = "",
  counterparty = "",
  reviewed = true,
): Movement => ({
  id,
  clientId,
  month: date.slice(0, 7),
  amount,
  extractedAmount: amount,
  description,
  date,
  account,
  sourceId,
  lineId: id,
  reference,
  counterparty,
  nature: "unknown",
  reviewed,
  note: "",
});
const fiscal = (
  id: string,
  clientId: string,
  amount: number,
  supplier: string,
  reference: string,
  date = "2026-11-05",
  type: FinancialDoc["type"] = "invoice",
  format: Source["format"] = "XML",
): FinancialDoc =>
  ({
    id,
    clientId,
    month: date.slice(0, 7),
    amount,
    supplier,
    reference,
    date,
    type,
    name: `${type === "invoice" ? "NF" : type === "receipt" ? "Comprovante" : "Relatório"} ${reference}`,
    sourceId: `source-${id}`,
    lineId: id,
    reviewed: true,
    note: "",
    ...{ _format: format },
  }) as FinancialDoc;
function documentSource(doc: FinancialDoc, format: Source["format"]): Source {
  const supplier = doc.supplier
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  const type =
    doc.type === "invoice"
      ? "nota-fiscal"
      : doc.type === "receipt"
        ? "comprovante"
        : "relatorio";
  return {
    id: doc.sourceId,
    name: `${type}_${doc.reference.replaceAll("/", "-")}_${supplier}.${format.toLowerCase()}`,
    format,
    clientId: doc.clientId,
    month: doc.month,
    lines: [
      {
        id: doc.lineId,
        label: doc.name,
        fields: {
          Cliente: companyName(doc.clientId),
          Data: doc.date,
          Fornecedor: doc.supplier,
          Referência: doc.reference,
          Valor: money(doc.amount),
          ...(doc.fee !== undefined
            ? {
                "Valor bruto": money(doc.amount),
                Taxa: money(doc.fee),
                "Valor líquido": money(doc.amount - doc.fee),
              }
            : {}),
        },
      },
    ],
  };
}
function bankSource(
  id: string,
  name: string,
  rows: Movement[],
  format: Source["format"] = "PDF",
): Source {
  return {
    id,
    name,
    format,
    clientId: rows[0].clientId,
    month: rows[0].month,
    lines: rows.map((m) => ({
      id: m.lineId,
      label: `Lançamento ${m.reference || m.id}`,
      fields: {
        Data: m.date,
        Descrição: m.description,
        Conta: m.account,
        Valor: money(m.amount),
        Referência: m.reference || "Não informada",
        "Valor em centavos": String(m.amount),
      },
    })),
  };
}
const suggestion = (
  id: string,
  movementId: string,
  documentId: string,
  allocation: number,
  explanation: string,
  evidence: string[],
  type: Relation["type"] = "invoice",
): Relation => ({
  id,
  movementId,
  documentId,
  allocation,
  explanation,
  evidence,
  type,
  status: "suggested",
});

export function initialCentral(): CentralState {
  const movements = [
    movement(
      "m-supplier",
      "c1",
      -125000,
      "PIX · Papelaria Ponto & Linha",
      "2026-11-05",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "E1250-05",
      "Papelaria Ponto & Linha",
    ),
    movement(
      "m-sales",
      "c1",
      97000,
      "Crédito de vendas · Rede Velo",
      "2026-11-06",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "VEND-606",
      "Rede Velo",
    ),
    movement(
      "m-partial",
      "c1",
      -60000,
      "Pagamento · Oficina das Máquinas",
      "2026-11-08",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "PARC-090",
      "Oficina das Máquinas",
    ),
    movement(
      "m-unknown",
      "c1",
      -24000,
      "PIX enviado · referência PX-240",
      "2026-11-14",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "PX-240",
    ),
    movement(
      "m-equal",
      "c1",
      -42000,
      "Pagamento por boleto",
      "2026-11-15",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "",
      "",
      false,
    ),
    movement(
      "m-transfer-out",
      "c1",
      -250000,
      "Transferência · conta da mesma titularidade",
      "2026-11-18",
      "Banco Jardim · 1086-1",
      "source-aurora",
      "TRF-701",
    ),
    movement(
      "m-transfer-in",
      "c1",
      250000,
      "Transferência recebida · Café Aurora",
      "2026-11-18",
      "Banco Vértice · 2048-1",
      "source-vertice",
      "TRF-701",
    ),
    movement(
      "m-correction",
      "c2",
      -78000,
      "Pagamento · Gráfica Traço",
      "2026-11-09",
      "Banco Jardim · 1086-2",
      "source-forma",
      "GT-809",
      "Gráfica Traço",
      false,
    ),
    movement(
      "m-installment-1",
      "c2",
      -110000,
      "Parcela 1 · Equipamentos Norte",
      "2026-11-03",
      "Banco Jardim · 1086-2",
      "source-forma",
      "EN-180",
      "Equipamentos Norte",
    ),
    movement(
      "m-installment-2",
      "c2",
      -70000,
      "Parcela 2 · Equipamentos Norte",
      "2026-11-20",
      "Banco Jardim · 1086-2",
      "source-forma",
      "EN-180",
      "Equipamentos Norte",
    ),
    movement(
      "m-flora-sales",
      "c3",
      38200,
      "Vendas · Rede Velo",
      "2026-11-12",
      "Banco Jardim · 1086-3",
      "source-flora",
      "VEND-312",
      "Rede Velo",
    ),
    movement(
      "m-october",
      "c1",
      -35500,
      "Serviços de manutenção",
      "2026-10-21",
      "Banco Jardim · 1086-1",
      "source-october",
      "MAN-1021",
      "Manutenção Verde",
    ),
  ];
  const docs: FinancialDoc[] = [
    fiscal("f-supplier", "c1", 125000, "Papelaria Ponto & Linha", "0418"),
    fiscal(
      "receipt-supplier",
      "c1",
      125000,
      "Papelaria Ponto & Linha",
      "E1250-05",
      "2026-11-05",
      "receipt",
      "PDF",
    ),
    {
      ...fiscal(
        "r-sales",
        "c1",
        100000,
        "Rede Velo",
        "VEND-606",
        "2026-11-06",
        "report",
        "CSV",
      ),
      fee: 3000,
    },
    fiscal(
      "f-partial",
      "c1",
      90000,
      "Oficina das Máquinas",
      "090",
      "2026-11-07",
    ),
    fiscal(
      "f-no-payment",
      "c1",
      76000,
      "Ateliê de Serviços",
      "117",
      "2026-11-22",
      "invoice",
      "PDF",
    ),
    fiscal(
      "f-equal-a",
      "c1",
      42000,
      "Embalagens Horizonte",
      "221",
      "2026-11-15",
    ),
    fiscal(
      "f-equal-b",
      "c1",
      42000,
      "Distribuidora Nascente",
      "337",
      "2026-11-15",
      "invoice",
      "PDF",
    ),
    fiscal(
      "f-installments",
      "c2",
      180000,
      "Equipamentos Norte",
      "EN-180",
      "2026-11-02",
    ),
    {
      ...fiscal(
        "receipt-copy",
        "c1",
        125000,
        "Papelaria Ponto & Linha",
        "E1250-05-cópia",
        "2026-11-05",
        "receipt",
        "PDF",
      ),
      duplicate: "suspected",
      reviewed: false,
    },
    {
      ...fiscal(
        "f-unidentified",
        "",
        68000,
        "Vasos & Raízes",
        "550",
        "2026-11-10",
        "invoice",
        "PDF",
      ),
      month: "",
      reviewed: false,
    },
  ];
  const sources = [
    bankSource(
      "source-aurora",
      "cafe-aurora_extrato_2026-11.pdf",
      movements.filter((m) => m.sourceId === "source-aurora"),
    ),
    bankSource(
      "source-vertice",
      "cafe-aurora_vertice_2026-11.pdf",
      movements.filter((m) => m.sourceId === "source-vertice"),
    ),
    bankSource(
      "source-forma",
      "estudio-forma_extrato_2026-11.pdf",
      movements
        .filter((m) => m.sourceId === "source-forma")
        .map((m) => (m.id === "m-correction" ? { ...m, amount: -87000 } : m)),
    ),
    bankSource(
      "source-flora",
      "flora-botanica_extrato_2026-11.ofx",
      movements.filter((m) => m.sourceId === "source-flora"),
      "OFX",
    ),
    bankSource(
      "source-october",
      "cafe-aurora_extrato_2026-10.pdf",
      movements.filter((m) => m.sourceId === "source-october"),
    ),
    ...docs.map((d) =>
      documentSource(
        d.id === "f-unidentified"
          ? { ...d, clientId: "c3", month: "2026-11" }
          : d,
        (d as FinancialDoc & { _format: Source["format"] })._format,
      ),
    ),
  ];
  const relations: Relation[] = [
    suggestion(
      "rel-supplier-invoice",
      "m-supplier",
      "f-supplier",
      125000,
      "O nome do fornecedor, a data e o valor coincidem. O comprovante traz a referência do PIX deste extrato.",
      [
        "Fornecedor: Papelaria Ponto & Linha",
        "Valor: R$ 1.250,00",
        "Data: 05/11/2026",
        "PIX E1250-05 no comprovante",
      ],
    ),
    suggestion(
      "rel-supplier-receipt",
      "m-supplier",
      "receipt-supplier",
      0,
      "O identificador E1250-05 aparece tanto no extrato quanto no comprovante.",
      [
        "Referência PIX E1250-05",
        "Conta de origem 1086-1",
        "Valor e data coincidem",
      ],
      "support",
    ),
    suggestion(
      "rel-sales",
      "m-sales",
      "r-sales",
      0,
      "O relatório VEND-606 informa R$ 1.000,00 de vendas e R$ 30,00 de taxa. O líquido de R$ 970,00 coincide com o crédito.",
      ["Referência VEND-606", "Bruto menos taxa = crédito bancário"],
      "support",
    ),
    {
      ...suggestion(
        "rel-partial",
        "m-partial",
        "f-partial",
        60000,
        "A referência PARC-090 identifica o pagamento como parte da nota 090.",
        ["Fornecedor e referência da nota coincidem"],
      ),
      status: "confirmed",
    },
    {
      ...suggestion(
        "rel-equal-a",
        "m-equal",
        "f-equal-a",
        42000,
        "Somente o valor e a data coincidem. O extrato não identifica o fornecedor nem o número da nota.",
        ["Valor: R$ 420,00", "Data: 15/11/2026"],
        "invoice",
      ),
      weak: true,
    },
    {
      ...suggestion(
        "rel-equal-b",
        "m-equal",
        "f-equal-b",
        42000,
        "Outra nota tem o mesmo valor e data, mas de um fornecedor diferente. Não há evidência suficiente para escolher automaticamente.",
        ["Valor: R$ 420,00", "Fornecedor diferente da outra nota"],
        "invoice",
      ),
      weak: true,
    },
    {
      id: "rel-transfer",
      movementId: "m-transfer-out",
      targetMovementId: "m-transfer-in",
      type: "transfer",
      allocation: 0,
      status: "suggested",
      explanation:
        "Os dois lados têm a referência TRF-701, valores opostos e contas do Café Aurora. Verifique a titularidade nas origens.",
      evidence: [
        "Mesma empresa",
        "Referência TRF-701 nos dois extratos",
        "R$ 2.500,00 em sentidos opostos",
      ],
    },
    {
      ...suggestion(
        "rel-installment-1",
        "m-installment-1",
        "f-installments",
        110000,
        "Primeira parcela identificada pela referência EN-180.",
        ["Referência EN-180"],
      ),
      status: "confirmed",
    },
    {
      ...suggestion(
        "rel-installment-2",
        "m-installment-2",
        "f-installments",
        70000,
        "Segunda parcela identificada pela referência EN-180.",
        ["Referência EN-180"],
      ),
      status: "confirmed",
    },
  ];
  return {
    movements,
    documents: docs,
    sources,
    relations,
    history: [],
    view: "work",
    client: "",
    month: "",
    account: "",
    search: "",
    tab: "movements",
    selected: null,
    trail: [],
    queue: [],
    selection: [],
    lastImport: null,
    converterReady: false,
  };
}

const event = (
  s: CentralState,
  title: string,
  detail: string,
  keys: string[],
  before?: Movement,
  beforeRelation?: Relation,
) => ({
  ...s,
  history: [
    ...s.history,
    {
      id: crypto.randomUUID(),
      time: new Date().toISOString(),
      title,
      detail,
      keys,
      ...(before ? { before: structuredClone(before) } : {}),
      ...(beforeRelation
        ? { beforeRelation: structuredClone(beforeRelation) }
        : {}),
    },
  ],
});
export const related = (s: CentralState, entity: Entity) =>
  s.relations.filter((r) =>
    entity.kind === "movement"
      ? r.movementId === entity.id || r.targetMovementId === entity.id
      : r.documentId === entity.id,
  );
export const sourceAmount = (s: CentralState, m: Movement) =>
  Number(
    s.sources
      .find((f) => f.id === m.sourceId)
      ?.lines.find((l) => l.id === m.lineId)?.fields["Valor em centavos"],
  );
export const remainingInvoice = (s: CentralState, id: string) =>
  (s.documents.find((d) => d.id === id)?.amount ?? 0) -
  s.relations
    .filter(
      (r) =>
        r.documentId === id && r.type === "invoice" && r.status === "confirmed",
    )
    .reduce((sum, r) => sum + r.allocation, 0);
export const movementAvailable = (s: CentralState, id: string, except = "") =>
  Math.abs(s.movements.find((m) => m.id === id)?.amount ?? 0) -
  s.relations
    .filter(
      (r) =>
        r.movementId === id &&
        r.type === "invoice" &&
        r.status === "confirmed" &&
        r.id !== except,
    )
    .reduce((sum, r) => sum + r.allocation, 0);
function validateRelation(s: CentralState, r: Relation) {
  const m = s.movements.find((m) => m.id === r.movementId);
  const d = s.documents.find((d) => d.id === r.documentId);
  if (
    !m ||
    (r.type !== "transfer" &&
      (!d ||
        !d.clientId ||
        d.clientId !== m.clientId ||
        d.duplicate === "copy"))
  )
    throw new Error("Escolha uma informação identificada do mesmo cliente.");
  if (r.type === "transfer") {
    const other = s.movements.find((row) => row.id === r.targetMovementId);
    if (
      !other ||
      other.clientId !== m.clientId ||
      other.account === m.account ||
      other.amount !== -m.amount
    )
      throw new Error(
        "As duas contas e os valores precisam corresponder à transferência. Revise os campos antes de confirmar.",
      );
  }
  if (r.type === "invoice") {
    const docAvailable =
      (d?.amount ?? 0) -
      s.relations
        .filter(
          (other) =>
            other.documentId === r.documentId &&
            other.id !== r.id &&
            other.status === "confirmed" &&
            other.type === "invoice",
        )
        .reduce((sum, other) => sum + other.allocation, 0);
    const available = Math.min(
      movementAvailable(s, r.movementId, r.id),
      docAvailable,
    );
    if (
      !Number.isSafeInteger(r.allocation) ||
      r.allocation <= 0 ||
      r.allocation > available
    )
      throw new Error(
        `O valor disponível para esta relação é ${money(available)}. Revise a parcela informada.`,
      );
  }
}
export function decideRelation(
  s: CentralState,
  id: string,
  status: Relation["status"],
): CentralState {
  const relation = s.relations.find((r) => r.id === id)!;
  if (status === "confirmed") validateRelation(s, relation);
  const updated = { ...relation, status };
  let movements = s.movements;
  if (relation.type === "transfer") {
    if (status === "confirmed")
      updated.priorNatures = [
        s.movements.find((m) => m.id === relation.movementId)!.nature,
        s.movements.find((m) => m.id === relation.targetMovementId)!.nature,
      ];
    if (status === "confirmed" || relation.status === "confirmed")
      movements = s.movements.map((m) =>
        m.id === relation.movementId
          ? {
              ...m,
              nature:
                status === "confirmed"
                  ? "transfer"
                  : (relation.priorNatures?.[0] ?? "unknown"),
            }
          : m.id === relation.targetMovementId
            ? {
                ...m,
                nature:
                  status === "confirmed"
                    ? "transfer"
                    : (relation.priorNatures?.[1] ?? "unknown"),
              }
            : m,
      );
  }
  const title =
    status === "confirmed"
      ? "Relação confirmada por você"
      : status === "rejected"
        ? "Sugestão rejeitada por você"
        : "Decisão desfeita; sugestão restaurada";
  return event(
    {
      ...s,
      movements,
      relations: s.relations.map((r) => (r.id === id ? updated : r)),
    },
    title,
    relation.type === "invoice"
      ? `${money(relation.allocation)} relacionados à nota. A origem não foi alterada.`
      : "A decisão se refere à associação entre as informações.",
    [relation.movementId, relation.documentId ?? relation.targetMovementId!],
  );
}
export function updateRelation(
  s: CentralState,
  id: string,
  documentId: string,
  allocation: number,
): CentralState {
  const r = s.relations.find((r) => r.id === id)!;
  const d = s.documents.find((d) => d.id === documentId)!;
  if (
    s.relations.some(
      (other) =>
        other.id !== id &&
        other.movementId === r.movementId &&
        other.documentId === documentId &&
        other.status !== "rejected",
    )
  )
    throw new Error(
      "Essa informação já aparece entre as relações desta movimentação.",
    );
  const corrected: Relation = {
    ...r,
    documentId,
    allocation: d.type === "invoice" ? allocation : 0,
    type: d.type === "invoice" ? "invoice" : "support",
    status: "confirmed",
    weak: false,
    explanation:
      "Relação corrigida manualmente por você após verificar as informações.",
    evidence: ["Seleção humana do documento e do valor relacionado"],
  };
  validateRelation(s, corrected);
  return event(
    {
      ...s,
      relations: s.relations.map((item) => (item.id === id ? corrected : item)),
    },
    "Relação corrigida e confirmada por você",
    `${d.name} · ${d.type === "invoice" ? money(allocation) : "documento de apoio"}. Anterior: ${s.documents.find((doc) => doc.id === r.documentId)?.name ?? "sem documento"} · ${money(r.allocation)}.`,
    [r.movementId, documentId, r.documentId ?? ""],
    undefined,
    r,
  );
}
export function undoRelationCorrection(
  s: CentralState,
  id: string,
): CentralState {
  const h = [...s.history]
    .reverse()
    .find((h) => h.beforeRelation?.id === id && !h.reverted);
  if (!h?.beforeRelation) return s;
  if (h.beforeRelation.status === "confirmed")
    validateRelation(s, h.beforeRelation);
  return event(
    {
      ...s,
      relations: s.relations.map((r) => (r.id === id ? h.beforeRelation! : r)),
      history: s.history.map((row) =>
        row.id === h.id ? { ...row, reverted: true } : row,
      ),
    },
    "Correção da relação desfeita",
    "Documento, parcela e decisão anteriores restaurados; o histórico foi preservado.",
    h.keys,
  );
}
export function addRelation(
  s: CentralState,
  movementId: string,
  documentId: string,
  allocation: number,
): CentralState {
  if (
    s.relations.some(
      (r) => r.movementId === movementId && r.documentId === documentId,
    )
  )
    throw new Error(
      "Essa relação já existe. Revise a sugestão ou restaure a decisão na lista.",
    );
  const d = s.documents.find((d) => d.id === documentId)!;
  const r = suggestion(
    crypto.randomUUID(),
    movementId,
    documentId,
    d.type === "invoice" ? allocation : 0,
    "Informação selecionada manualmente por você.",
    ["Associação humana; consulte as origens"],
    d.type === "invoice" ? "invoice" : "support",
  );
  return decideRelation(
    { ...s, relations: [...s.relations, r] },
    r.id,
    "confirmed",
  );
}
export function updateMovement(
  s: CentralState,
  id: string,
  patch: Partial<
    Pick<
      Movement,
      "amount" | "date" | "description" | "counterparty" | "nature"
    >
  >,
  note: string,
): CentralState {
  const original = s.movements.find((m) => m.id === id)!;
  const changed = { ...original, ...patch, reviewed: false };
  if (
    !Number.isSafeInteger(changed.amount) ||
    !changed.date ||
    !changed.description.trim()
  )
    throw new Error("Preencha data, descrição e um valor válido.");
  changed.month = changed.date.slice(0, 7);
  if (!periods.includes(changed.month))
    throw new Error(
      "Escolha uma data de outubro ou novembro de 2026 para este cenário.",
    );
  const allocated = Math.abs(original.amount) - movementAvailable(s, id);
  if (Math.abs(changed.amount) < allocated)
    throw new Error(
      `Há ${money(allocated)} em relações confirmadas. Desfaça essas relações antes de reduzir o valor.`,
    );
  return event(
    { ...s, movements: s.movements.map((m) => (m.id === id ? changed : m)) },
    "Informação extraída corrigida por você",
    `${money(original.amount)} → ${money(changed.amount)}. ${note || "Campos revisados manualmente."}`,
    [id],
    original,
  );
}
export function undoCorrection(s: CentralState, id: string): CentralState {
  const entry = [...s.history]
    .reverse()
    .find((h) => h.before?.id === id && !h.reverted);
  if (!entry?.before) return s;
  const allocated =
    Math.abs(s.movements.find((m) => m.id === id)!.amount) -
    movementAvailable(s, id);
  if (Math.abs(entry.before.amount) < allocated)
    throw new Error(
      "Desfaça as relações confirmadas que excedem o valor anterior antes de restaurá-lo.",
    );
  return event(
    {
      ...s,
      movements: s.movements.map((m) =>
        m.id === id ? { ...entry.before!, reviewed: false } : m,
      ),
      history: s.history.map((h) =>
        h.id === entry.id ? { ...h, reverted: true } : h,
      ),
    },
    "Correção desfeita por você",
    `Valor anterior restaurado: ${money(entry.before.amount)}. A correção permanece registrada no histórico.`,
    [id],
  );
}
export function reviewEntity(s: CentralState, entity: Entity): CentralState {
  if (entity.kind === "movement") {
    const m = s.movements.find((m) => m.id === entity.id)!;
    if (m.amount !== sourceAmount(s, m))
      throw new Error(
        "O valor ainda difere do original. Corrija o campo antes de marcar como revisado.",
      );
    return event(
      {
        ...s,
        movements: s.movements.map((row) =>
          row.id === entity.id ? { ...row, reviewed: true } : row,
        ),
      },
      "Informação revisada por você",
      "Conferência dos campos com a origem. Esta ação não confirma relações nem conciliação.",
      [entity.id],
    );
  }
  const d = s.documents.find((d) => d.id === entity.id)!;
  if (!d.clientId || !d.month)
    throw new Error("Identifique cliente e mês antes de confirmar.");
  return event(
    {
      ...s,
      documents: s.documents.map((row) =>
        row.id === entity.id ? { ...row, reviewed: true } : row,
      ),
    },
    "Documento revisado por você",
    "Identificação e dados conferidos; nenhum pagamento foi presumido.",
    [entity.id],
  );
}
export function identifyDocument(
  s: CentralState,
  id: string,
  clientId: string,
  month: string,
): CentralState {
  if (!clientId || !month)
    throw new Error("Escolha o cliente e o mês que constam no original.");
  return event(
    {
      ...s,
      documents: s.documents.map((d) =>
        d.id === id ? { ...d, clientId, month, reviewed: true } : d,
      ),
    },
    "Documento identificado por você",
    `${companyName(clientId)} · ${monthName(month)}.`,
    [id],
  );
}
export function resolveDuplicate(
  s: CentralState,
  id: string,
  duplicate: FinancialDoc["duplicate"],
): CentralState {
  if (
    duplicate === "copy" &&
    s.relations.some((r) => r.documentId === id && r.status === "confirmed")
  ) {
    throw new Error(
      "Desfaça as relações confirmadas deste documento antes de marcá-lo como cópia.",
    );
  }
  return event(
    {
      ...s,
      documents: s.documents.map((d) =>
        d.id === id ? { ...d, duplicate } : d,
      ),
    },
    duplicate === "copy"
      ? "Documento marcado como cópia por você"
      : duplicate === "distinct"
        ? "Documento mantido como distinto por você"
        : "Decisão sobre a cópia desfeita",
    "O arquivo original foi preservado. Nenhuma movimentação foi removida.",
    [id],
  );
}
export function followInvoice(
  s: CentralState,
  id: string,
  following: boolean,
): CentralState {
  return event(
    {
      ...s,
      documents: s.documents.map((d) =>
        d.id === id ? { ...d, following } : d,
      ),
    },
    following
      ? "Pagamento parcial em acompanhamento"
      : "Acompanhamento desfeito",
    "O valor sem relação conhecida continua visível. Não foi presumida inadimplência.",
    [id],
  );
}

export type Task = {
  id: string;
  title: string;
  detail: string;
  entity: Entity;
  clientId: string;
  month: string;
  category: string;
};
export function tasks(s: CentralState): Task[] {
  const result: Task[] = [];
  for (const m of s.movements) {
    const relations = related(s, { kind: "movement", id: m.id });
    let task: Pick<Task, "id" | "title" | "detail" | "category"> | null = null;
    if (m.amount !== sourceAmount(s, m))
      task = {
        id: `value-${m.id}`,
        title: "Conferir valor no original",
        detail: `${money(m.amount)} extraídos · ${money(sourceAmount(s, m))} no original`,
        category: "Valor a conferir",
      };
    else if (
      relations.some((r) => r.status === "suggested" && r.movementId === m.id)
    )
      task = {
        id: `relation-${m.id}`,
        title: relations.some((r) => r.weak)
          ? "Investigar duas notas de mesmo valor"
          : relations.some((r) => r.type === "transfer")
            ? "Verificar transferência entre contas"
            : "Verificar possíveis relações",
        detail: m.description,
        category: "Relação a verificar",
      };
    else if (!m.reviewed)
      task = {
        id: `review-${m.id}`,
        title: "Confirmar informação extraída",
        detail: m.description,
        category: "Confirmar informação",
      };
    else if (
      m.nature === "unknown" &&
      !relations.some((r) => r.status !== "rejected")
    )
      task = {
        id: `nature-${m.id}`,
        title: "Entender movimentação",
        detail:
          "Sem apoio conhecido nesta base. A natureza pode ser informada após verificar a origem.",
        category: "Natureza não identificada",
      };
    if (task)
      result.push({
        ...task,
        entity: { kind: "movement", id: m.id },
        clientId: m.clientId,
        month: m.month,
      });
  }
  for (const d of s.documents) {
    if (d.duplicate === "copy") continue;
    let task: Pick<Task, "id" | "title" | "detail" | "category"> | null = null;
    if (!d.clientId || !d.month)
      task = {
        id: `identify-${d.id}`,
        title: "Identificar cliente e mês",
        detail: d.name,
        category: "Identificação",
      };
    else if (d.duplicate === "suspected")
      task = {
        id: `duplicate-${d.id}`,
        title: "Verificar possível cópia",
        detail:
          "Referência e valor semelhantes; os dois arquivos foram preservados.",
        category: "Possível duplicidade",
      };
    else if (
      d.type === "invoice" &&
      remainingInvoice(s, d.id) > 0 &&
      remainingInvoice(s, d.id) < d.amount &&
      !d.following
    )
      task = {
        id: `partial-${d.id}`,
        title: "Acompanhar pagamento parcial",
        detail: `${money(remainingInvoice(s, d.id))} ainda não relacionados a pagamentos conhecidos.`,
        category: "Relação parcial",
      };
    else if (!d.reviewed)
      task = {
        id: `document-${d.id}`,
        title: "Confirmar informação recebida",
        detail: d.name,
        category: "Confirmar informação",
      };
    if (task)
      result.push({
        ...task,
        entity: { kind: "document", id: d.id },
        clientId: d.clientId,
        month: d.month,
      });
  }
  return result.sort(
    (a, b) =>
      Number(b.category === "Valor a conferir") -
      Number(a.category === "Valor a conferir"),
  );
}

export const importChoices = [
  {
    id: "late-invoice",
    name: "Nota que esclarece o PIX de R$ 240",
    file: "nf_manutencao_PX-240.xml",
    format: "XML",
  },
  {
    id: "receipt-pdf",
    name: "Comprovante do mesmo PIX",
    file: "pix_PX-240.pdf",
    format: "PDF",
  },
  {
    id: "bank-ofx",
    name: "Movimentações da Órbita Tecnologia",
    file: "orbita_novembro.ofx",
    format: "OFX",
  },
  {
    id: "invoice-pdf",
    name: "Nota de treinamento da Órbita",
    file: "nf_treinamento_91.pdf",
    format: "PDF",
  },
  {
    id: "sales-csv",
    name: "Vendas e taxas da Flora Botânica",
    file: "flora_vendas_novembro.csv",
    format: "CSV",
  },
  {
    id: "costs-xlsx",
    name: "Relatório de despesas do Estúdio Forma",
    file: "forma_despesas.xlsx",
    format: "Excel",
  },
  {
    id: "duplicate-statement",
    name: "Mesmo extrato do Café Aurora",
    file: "cafe-aurora_extrato_2026-11.pdf",
    format: "PDF",
  },
];
function fixture(id: string): {
  movements: Movement[];
  documents: FinancialDoc[];
  source: Source;
} {
  if (id === "duplicate-statement")
    return {
      movements: [],
      documents: [],
      source: initialCentral().sources[0],
    };
  if (id === "bank-ofx" || id === "converter") {
    const client = id === "converter" ? "c1" : "c4";
    const rows = [
      movement(
        `m-${id}-1`,
        client,
        -159000,
        "Treinamento · Escola Prisma",
        "2026-11-10",
        `Banco Jardim · ${id === "converter" ? "5080-1" : "1086-4"}`,
        `source-${id}`,
        "CURS-91",
        "Escola Prisma",
      ),
      movement(
        `m-${id}-2`,
        client,
        420000,
        "Recebimento de serviços",
        "2026-11-19",
        `Banco Jardim · ${id === "converter" ? "5080-1" : "1086-4"}`,
        `source-${id}`,
        "SERV-19",
        "Cliente de serviços",
      ),
    ];
    return {
      movements: rows,
      documents: [],
      source: bankSource(
        `source-${id}`,
        id === "converter"
          ? "extrato_exemplo_conversor.pdf"
          : "orbita_novembro.ofx",
        rows,
        id === "converter" ? "PDF" : "OFX",
      ),
    };
  }
  let d: FinancialDoc;
  let format: Source["format"];
  if (id === "late-invoice") {
    d = fiscal(
      "f-late",
      "c1",
      24000,
      "Manutenção Verde",
      "PX-240",
      "2026-11-14",
    );
    format = "XML";
  } else if (id === "receipt-pdf") {
    d = fiscal(
      "receipt-late",
      "c1",
      24000,
      "Manutenção Verde",
      "PX-240",
      "2026-11-14",
      "receipt",
    );
    format = "PDF";
  } else if (id === "invoice-pdf") {
    d = fiscal(
      "f-training",
      "c4",
      159000,
      "Escola Prisma",
      "CURS-91",
      "2026-11-10",
    );
    format = "PDF";
  } else if (id === "sales-csv") {
    d = {
      ...fiscal(
        "r-flora",
        "c3",
        40000,
        "Rede Velo",
        "VEND-312",
        "2026-11-12",
        "report",
      ),
      fee: 1800,
    };
    format = "CSV";
  } else {
    d = {
      ...fiscal(
        "r-costs",
        "c2",
        45000,
        "Despesas informadas pelo cliente",
        "DESP-11",
        "2026-11-26",
        "report",
      ),
      reviewed: false,
    };
    format = "XLSX";
  }
  return {
    movements: [],
    documents: [d],
    source: {
      ...documentSource(d, format),
      name: importChoices.find((c) => c.id === id)!.file,
    },
  };
}
export const converterExample = () => fixture("converter");
export function importExamples(
  s: CentralState,
  ids: string[],
): { state: CentralState; result: ImportResult } {
  let next = structuredClone(s);
  const result: ImportResult = {
    added: [],
    duplicates: [],
    movements: 0,
    fiscal: 0,
    otherDocuments: 0,
    suggestions: 0,
    attention: 0,
  };
  for (const id of new Set(ids)) {
    const incoming = fixture(id);
    if (next.sources.some((source) => source.id === incoming.source.id)) {
      result.duplicates.push(incoming.source.name);
      continue;
    }
    next.sources.push(incoming.source);
    next.movements.push(...incoming.movements);
    next.documents.push(...incoming.documents);
    result.added.push(incoming.source.name);
    result.movements += incoming.movements.length;
    result.fiscal += incoming.documents.filter(
      (d) => d.type === "invoice",
    ).length;
    result.otherDocuments += incoming.documents.filter(
      (d) => d.type !== "invoice",
    ).length;
  }
  const possible = [
    suggestion(
      "rel-late",
      "m-unknown",
      "f-late",
      24000,
      "A nova nota informa a referência PX-240, também presente no PIX. Valor e data coincidem.",
      ["Referência PX-240", "Valor: R$ 240,00", "Data: 14/11/2026"],
    ),
    suggestion(
      "rel-late-receipt",
      "m-unknown",
      "receipt-late",
      0,
      "O comprovante recebido informa o identificador PX-240 do extrato.",
      ["PIX PX-240", "Valor e data coincidem"],
      "support",
    ),
    suggestion(
      "rel-training",
      "m-bank-ofx-1",
      "f-training",
      159000,
      "Fornecedor, referência CURS-91, valor e data coincidem entre a nota e o OFX.",
      ["Escola Prisma", "CURS-91"],
      "invoice",
    ),
    suggestion(
      "rel-flora",
      "m-flora-sales",
      "r-flora",
      0,
      "O relatório VEND-312 explica o crédito de R$ 382,00: R$ 400,00 em vendas menos R$ 18,00 de taxa.",
      ["Referência VEND-312", "Bruto menos taxa = líquido"],
      "support",
    ),
  ];
  for (const r of possible)
    if (
      !next.relations.some((old) => old.id === r.id) &&
      next.movements.some((m) => m.id === r.movementId) &&
      next.documents.some((d) => d.id === r.documentId)
    ) {
      next.relations.push(r);
      result.suggestions++;
    }
  const changedIds = new Set([
    ...next.movements
      .filter((m) => !s.movements.some((old) => old.id === m.id))
      .map((m) => m.id),
    ...next.documents
      .filter((d) => !s.documents.some((old) => old.id === d.id))
      .map((d) => d.id),
    ...next.relations
      .filter((r) => !s.relations.some((old) => old.id === r.id))
      .map((r) => r.movementId),
  ]);
  result.attention = tasks(next).filter((t) =>
    changedIds.has(t.entity.id),
  ).length;
  next = event(
    next,
    "Recebimento simulado concluído",
    `${result.added.length} novos arquivos. ${result.duplicates.length} arquivos já conhecidos; movimentos preservados sem duplicação.`,
    [...changedIds],
  );
  next.lastImport = result;
  return { state: next, result };
}
export function matchesSearch(
  s: CentralState,
  entity: Movement | FinancialDoc,
  query: string,
) {
  const normalize = (text: string) =>
    text
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();
  const fields =
    "description" in entity
      ? `${entity.description} ${entity.counterparty} ${entity.account}`
      : `${entity.name} ${entity.supplier}`;
  return normalize(
    `${fields} ${entity.reference} ${entity.date} ${entity.date.split("-").reverse().join("/")} ${money(entity.amount)} ${(entity.amount / 100).toFixed(2)} ${s.sources.find((source) => source.id === entity.sourceId)?.name} ${companyName(entity.clientId)}`,
  ).includes(normalize(query));
}
