import * as e1 from "../finance/model";
export {
  money,
  numericMoney,
  dateLabel,
  monthLabel,
  parseMoney,
  categories,
  categoryLabel,
  emptyFilter,
  endOfMonth,
} from "../finance/model";
export type {
  Context,
  Movement,
  Statement,
  TableFilter,
  Group,
  Direction,
  Edit,
  History,
} from "../finance/model";
import type {
  Context,
  Movement,
  Statement,
  TableFilter,
  Edit,
} from "../finance/model";

export const E2_KEY = "ofx-ux-lab-e2-v1";
export const normalize = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
export type Client = {
  id: string;
  name: string;
  sector: string;
  initials: string;
};
export type BankAccount = {
  id: string;
  companyId: string;
  bank: string;
  number: string;
  name: string;
  initial: number;
  color: string;
};
export type FileKind = "statement" | "invoice" | "receipt" | "other";
export const kindNames: Record<FileKind, string> = {
  statement: "Extrato bancário",
  invoice: "Nota fiscal",
  receipt: "Comprovante",
  other: "Outro documento",
};
export type LabFile = {
  id: string;
  name: string;
  kind: FileKind;
  companyId: string;
  month: string;
  fingerprint: string;
  sourceId?: string;
  originalData?: string;
  mime?: string;
  note?: string;
};
export type Preparation = {
  sourceId: string;
  companyId: string;
  accountId: string;
  edits: Record<string, Edit>;
  reviewed: boolean;
  corrected: boolean;
};
export type Navigation = {
  scope: "office" | "company";
  view: "clients" | "converter" | "documents" | "finance";
  financeView: "monthly" | "movements" | "accounts" | "coverage";
};
export type FinanceState = e1.FinanceState & {
  clients: Client[];
  accounts: BankAccount[];
  placements: Record<string, { companyId: string; accountId: string }>;
  files: LabFile[];
  documentIds: string[];
  conversionIds: string[];
  preparations: Record<string, Preparation>;
  nav: Navigation;
  reviewId: string | null;
  sourceFilter: string;
  documentFilter: {
    query: string;
    kind: string;
    companyId: string;
    month: string;
    accountId?: string;
  };
  returnTo: null | {
    nav: Navigation;
    context: Context;
    table: TableFilter;
    sourceFilter: string;
  };
};

const extraAmounts = [
  485000, -98000, 230000, -42000, -65000, 180000, -87500, -8900,
];
function extraSource(
  id: string,
  accountId: string,
  month: string,
  closing?: number,
) {
  const net = extraAmounts.reduce((a, b) => a + b, 0);
  const opening = closing === undefined ? 1230000 : closing - net;
  let balance = opening;
  const rows: Movement[] = extraAmounts.map((amount, i) => {
    balance += amount;
    const description = [
      "PIX RECEBIDO MERCADO DA PRAÇA",
      "PAGAMENTO PIX PAPELARIA PONTO & LINHA",
      "CRÉDITO CARTÕES REDE VELO",
      "PAGAMENTO SERVIÇOS",
      "PAGAMENTO FORNECEDOR",
      "PIX RECEBIDO CASA CENTRAL",
      "PAGAMENTO TRIBUTOS",
      "TARIFA BANCÁRIA",
    ][i];
    return {
      id: `${id}-${i}`,
      sourceId: id,
      companyId: "aurora",
      accountId,
      date: `${month}-${String(3 + i * 3).padStart(2, "0")}`,
      description,
      originalDescription: description,
      counterparty: [
        "Mercado da Praça",
        "Papelaria Ponto & Linha",
        "Rede Velo",
        "Ateliê de Serviços",
        "Distribuidora Solar",
        "Casa Central",
        "Arrecadação municipal",
        "Banco",
      ][i],
      category:
        amount > 0
          ? "Recebimentos de clientes"
          : i === 7
            ? "Tarifas bancárias"
            : "Fornecedores",
      amount,
      originalAmount: amount,
      balance,
      transfer: false,
      reference: `E2${id}${i}`,
      note: "",
    };
  });
  return {
    source: {
      id,
      accountId,
      companyId: "aurora",
      from: `${month}-01`,
      to: e1.endOfMonth(month),
      opening,
      closing: balance,
      name: `${id}.pdf`,
      format: "PDF",
    } as Statement,
    rows,
  };
}
const unidentified = extraSource(
  "aurora-lago-novembro",
  "aurora-lago",
  "2026-11",
);
const previous = extraSource(
  "aurora-jardim-maio",
  "aurora-1",
  "2026-05",
  e1.accounts[0].initial,
);
export const sourceTemplates = [
  ...e1.statements.map((source) =>
    source.id === e1.seed.missing[1]
      ? {
          ...source,
          format: "PDF" as const,
          name: "flora_vertice_novembro.pdf",
        }
      : source,
  ),
  unidentified.source,
  previous.source,
];
export const originalRows = [
  ...e1.rawMovements,
  ...unidentified.rows,
  ...previous.rows,
];
const makeFile = (id: string, sourceId: string): LabFile => {
  const source = sourceTemplates.find((s) => s.id === sourceId)!;
  return {
    id,
    name: source.name,
    kind: "statement",
    companyId: source.companyId,
    month: source.from.slice(0, 7),
    sourceId,
    fingerprint: `source:${sourceId}`,
  };
};
export const examples: LabFile[] = [
  {
    ...makeFile("forma-complemento", e1.seed.missing[0]),
    name: "forma_vertice_agosto_16-31.ofx",
  },
  {
    ...makeFile("flora-correcao", e1.seed.missing[1]),
    name: "flora_vertice_novembro.pdf",
  },
  {
    ...makeFile("aurora-conta", unidentified.source.id),
    name: "aurora_conta_nao_identificada.pdf",
  },
  {
    ...makeFile("aurora-maio", previous.source.id),
    name: "aurora_jardim_maio.pdf",
  },
  {
    ...makeFile("aurora-repetido", "aurora-1_2026-11-01_2026-11-30"),
    name: "aurora_jardim_novembro_copia.pdf",
  },
  {
    id: "nota-flora",
    name: "flora_nota_052.pdf",
    kind: "invoice",
    companyId: "flora",
    month: "2026-11",
    fingerprint: "example:nota-flora",
    note: "Nota fiscal 052 · Flores de Serra · R$ 1.800,00. Documento de demonstração.",
  },
  {
    id: "comprovante-forma",
    name: "forma_comprovante_pix.pdf",
    kind: "receipt",
    companyId: "forma",
    month: "2026-11",
    fingerprint: "example:comprovante-forma",
    note: "Comprovante PIX · Estúdio Forma · R$ 870,00. Não cria uma movimentação bancária.",
  },
  {
    id: "contrato-forma",
    name: "contrato_espaco.pdf",
    kind: "other",
    companyId: "",
    month: "",
    fingerprint: "example:contrato-forma",
    note: "Contrato de utilização de espaço. Empresa e competência não identificadas.",
  },
];
export const supportFiles: LabFile[] = [
  {
    id: "apoio-nota",
    name: "aurora_nota_0418.pdf",
    kind: "invoice",
    companyId: "aurora",
    month: "2026-11",
    fingerprint: "support:nota",
    note: "Nota fiscal 0418 · Papelaria Ponto & Linha · R$ 1.250,00 · Café Aurora.",
  },
  {
    id: "apoio-pix",
    name: "aurora_pix_papelaria.pdf",
    kind: "receipt",
    companyId: "aurora",
    month: "2026-11",
    fingerprint: "support:pix",
    note: "Comprovante de pagamento · 06/11/2026 · R$ 1.250,00 · Papelaria Ponto & Linha.",
  },
];
export const relatedFiles = (movementId: string) =>
  movementId === "aurora-1-2026-11-7" ? supportFiles.map((f) => f.id) : [];
export function initialIntegrated(): FinanceState {
  const base = e1.initialFinance();
  const files = base.imported
    .map((id) => makeFile(`original:${id}`, id))
    .concat(supportFiles);
  return {
    ...base,
    clients: e1.companies.map((c) => ({ ...c })),
    accounts: e1.accounts.map((a) => ({ ...a })),
    placements: Object.fromEntries(
      e1.statements
        .filter((s) => base.imported.includes(s.id))
        .map((s) => [s.id, { companyId: s.companyId, accountId: s.accountId }]),
    ),
    files,
    documentIds: files.map((f) => f.id),
    conversionIds: [],
    preparations: {},
    nav: { scope: "office", view: "clients", financeView: "monthly" },
    reviewId: null,
    sourceFilter: "",
    documentFilter: { query: "", kind: "", companyId: "", month: "" },
    returnTo: null,
  };
}
export const companyName = (id: string, s?: FinanceState) =>
  (s?.clients ?? e1.companies).find((c) => c.id === id)?.name ??
  "Empresa não identificada";
export const accountLabel = (id: string, s?: FinanceState) => {
  const a = (s?.accounts ?? e1.accounts).find((a) => a.id === id);
  return a ? `${a.bank} · ${a.number}` : "Conta não identificada";
};
export const scopedAccounts = (ctx: Context, s: FinanceState) =>
  s.accounts.filter(
    (a) =>
      a.companyId === ctx.companyId &&
      (!ctx.accountIds.length || ctx.accountIds.includes(a.id)),
  );
export const statementsFor = (s: FinanceState) =>
  sourceTemplates
    .filter((f) => s.imported.includes(f.id))
    .map((f) => ({ ...f, ...s.placements[f.id] }));
export const effectiveRow = (s: FinanceState, r: Movement): Movement => ({
  ...r,
  ...s.placements[r.sourceId],
  ...s.edits[r.id],
});
export const allRows = (s: FinanceState) =>
  originalRows
    .filter((r) => s.imported.includes(r.sourceId))
    .map((r) => effectiveRow(s, r));
export const rowsFor = (s: FinanceState, ctx: Context) =>
  allRows(s).filter(
    (r) =>
      r.companyId === ctx.companyId &&
      r.date >= ctx.from &&
      r.date <= ctx.to &&
      (!ctx.accountIds.length || ctx.accountIds.includes(r.accountId)),
  );
export const totals = e1.totals;
const nextDate = (d: string, step = 1) =>
  new Date(new Date(`${d}T12:00:00Z`).getTime() + step * 86400000)
    .toISOString()
    .slice(0, 10);
export function coverage(s: FinanceState, ctx: Context) {
  const gaps: { accountId: string; from: string; to: string }[] = [];
  for (const a of scopedAccounts(ctx, s)) {
    let cursor = ctx.from;
    for (const f of statementsFor(s)
      .filter(
        (f) => f.accountId === a.id && f.from <= ctx.to && f.to >= ctx.from,
      )
      .sort((a, b) => a.from.localeCompare(b.from))) {
      if (f.from > cursor)
        gaps.push({ accountId: a.id, from: cursor, to: nextDate(f.from, -1) });
      if (f.to >= cursor) cursor = nextDate(f.to);
    }
    if (cursor <= ctx.to)
      gaps.push({ accountId: a.id, from: cursor, to: ctx.to });
  }
  return { complete: scopedAccounts(ctx, s).length > 0 && !gaps.length, gaps };
}
export function position(s: FinanceState, ctx: Context) {
  const rows = rowsFor(s, ctx);
  const accountPositions = scopedAccounts(ctx, s).map((account) => {
    const sources = statementsFor(s).filter((f) => f.accountId === account.id);
    const first = sources.find((f) => f.from <= ctx.from && f.to >= ctx.from),
      last = sources.find((f) => f.from <= ctx.to && f.to >= ctx.to);
    const opening = first
      ? first.opening +
        originalRows
          .filter((r) => r.sourceId === first.id && r.date < ctx.from)
          .reduce((n, r) => n + r.originalAmount, 0)
      : null;
    const closing = last
      ? last.opening +
        originalRows
          .filter((r) => r.sourceId === last.id && r.date <= ctx.to)
          .reduce((n, r) => n + r.originalAmount, 0)
      : null;
    const complete = coverage(s, { ...ctx, accountIds: [account.id] }).complete,
      t = totals(rows.filter((r) => r.accountId === account.id));
    const calculated = complete && opening !== null ? opening + t.net : null;
    return {
      account,
      opening,
      closing,
      calculated,
      complete,
      totals: t,
      first,
      last,
      difference:
        calculated !== null && closing !== null ? calculated - closing : null,
    };
  });
  const sum = (key: "opening" | "closing" | "calculated") =>
    !accountPositions.length || accountPositions.some((a) => a[key] === null)
      ? null
      : accountPositions.reduce((n, a) => n + a[key]!, 0);
  const opening = sum("opening"),
    closing = sum("closing"),
    calculated = sum("calculated");
  return {
    accounts: accountPositions,
    opening,
    closing,
    calculated,
    difference:
      calculated !== null && closing !== null ? calculated - closing : null,
    complete: coverage(s, ctx).complete,
    totals: totals(rows),
  };
}
export function monthContexts(ctx: Context) {
  const result: Context[] = [];
  let month = ctx.from.slice(0, 7);
  while (`${month}-01` <= ctx.to && result.length < 24) {
    result.push({
      ...ctx,
      from: ctx.from > `${month}-01` ? ctx.from : `${month}-01`,
      to: ctx.to < e1.endOfMonth(month) ? ctx.to : e1.endOfMonth(month),
    });
    month = nextDate(e1.endOfMonth(month)).slice(0, 7);
  }
  return result;
}
export function selectRows(
  rows: Movement[],
  filter: Partial<TableFilter>,
  s?: FinanceState,
) {
  const result = e1.selectRows(rows, { ...filter, query: "" }),
    query = normalize(filter.query ?? "").trim();
  return query
    ? result.filter((r) =>
        normalize(
          [
            r.description,
            r.originalDescription,
            r.counterparty,
            r.date,
            e1.dateLabel(r.date),
            e1.numericMoney(r.amount),
            e1.numericMoney(r.amount).replaceAll(".", ""),
            r.reference,
            e1.categoryLabel(r),
            accountLabel(r.accountId, s),
          ].join(" "),
        ).includes(query),
      )
    : result;
}
export function groupRows(rows: Movement[], group: e1.Group, s?: FinanceState) {
  if (group === "account") {
    const ids = [...new Set(rows.map((r) => r.accountId))];
    return ids.map((id) => {
      const grouped = rows.filter((r) => r.accountId === id);
      return {
        key: id,
        label: accountLabel(id, s),
        rows: grouped,
        totals: totals(grouped),
      };
    });
  }
  return e1.groupRows(rows, group);
}
export function updateMovement(
  s: FinanceState,
  id: string,
  patch: Edit,
): FinanceState {
  const row = originalRows.find((r) => r.id === id);
  if (!row || !s.imported.includes(row.sourceId))
    throw Error("Movimentação não disponível.");
  validateEdit(row, patch);
  const before = s.edits[id],
    after = { ...before, ...patch };
  return {
    ...s,
    edits: { ...s.edits, [id]: after },
    history: [
      ...s.history,
      {
        id: crypto.randomUUID(),
        movementId: id,
        at: new Date().toISOString(),
        before,
        after,
        action: "Informações alteradas no Financeiro",
      },
    ],
  };
}
function validateEdit(row: Movement, patch: Edit) {
  if (
    patch.amount !== undefined &&
    (!Number.isSafeInteger(patch.amount) ||
      patch.amount === 0 ||
      Math.abs(patch.amount) > 1e9)
  )
    throw Error(
      "Informe um valor diferente de zero, com até duas casas decimais.",
    );
  if (
    row.transfer &&
    patch.amount !== undefined &&
    patch.amount !== row.originalAmount
  )
    throw Error(
      "O valor da transferência conhecida deve permanecer igual ao original.",
    );
  if (patch.description !== undefined && !patch.description.trim())
    throw Error("Informe uma descrição.");
}
export function undoEdit(s: FinanceState, id: string): FinanceState {
  const last = [...s.history]
    .reverse()
    .find((h) => h.movementId === id && !h.undone);
  if (!last) return s;
  const edits = { ...s.edits };
  if (last.before) edits[id] = last.before;
  else delete edits[id];
  return {
    ...s,
    edits,
    history: s.history.map((h) =>
      h.id === last.id ? { ...h, undone: true } : h,
    ),
  };
}
export function ensurePreparation(s: FinanceState, id: string): FinanceState {
  if (s.preparations[id]) return s;
  const file = s.files.find((f) => f.id === id);
  if (!file?.sourceId || file.kind !== "statement") return s;
  const src = sourceTemplates.find((f) => f.id === file.sourceId)!;
  const source = s.placements[src.id] ?? src;
  const edits: Record<string, Edit> = {};
  if (id === "flora-correcao" && !s.imported.includes(src.id)) {
    const row = originalRows.find((r) => r.sourceId === src.id)!;
    edits[row.id] = { amount: row.amount + 5000 };
  }
  return {
    ...s,
    preparations: {
      ...s.preparations,
      [id]: {
        sourceId: src.id,
        companyId: source.companyId,
        accountId: s.accounts.some((a) => a.id === source.accountId)
          ? source.accountId
          : "",
        edits,
        reviewed: false,
        corrected: false,
      },
    },
  };
}
export function receiveExamples(
  s: FinanceState,
  ids: string[],
  mode: "converter" | "documents",
): FinanceState {
  let result = { ...s, files: [...s.files] };
  const incoming = examples.filter((f) => ids.includes(f.id));
  for (const file of incoming)
    if (!result.files.some((f) => f.id === file.id))
      result.files.push({ ...file });
  if (mode === "documents")
    result = archiveFiles(
      result,
      incoming.map((f) => f.id),
    );
  else {
    result = {
      ...result,
      conversionIds: [
        ...new Set([...result.conversionIds, ...incoming.map((f) => f.id)]),
      ],
    };
    for (const f of incoming) result = ensurePreparation(result, f.id);
  }
  return result;
}
export function archiveFiles(s: FinanceState, ids: string[]): FinanceState {
  const documentIds = [...s.documentIds],
    known = new Set(
      documentIds.map((id) => s.files.find((f) => f.id === id)?.fingerprint),
    );
  for (const id of ids) {
    const f = s.files.find((f) => f.id === id);
    if (f && !known.has(f.fingerprint)) {
      documentIds.push(id);
      known.add(f.fingerprint);
    }
  }
  return { ...s, documentIds };
}
export const preparationRows = (s: FinanceState, id: string) => {
  const p = s.preparations[id];
  return p
    ? originalRows
        .filter((r) => r.sourceId === p.sourceId)
        .map((r) => ({
          ...r,
          ...(s.imported.includes(p.sourceId) ? s.edits[r.id] : p.edits[r.id]),
        }))
    : [];
};
export const preparationDifference = (s: FinanceState, id: string) => {
  const p = s.preparations[id];
  if (!p) return 0;
  const f = sourceTemplates.find((f) => f.id === p.sourceId)!;
  return f.opening + totals(preparationRows(s, id)).net - f.closing;
};
export function editPreparedRow(
  s: FinanceState,
  id: string,
  rowId: string,
  patch: Edit,
): FinanceState {
  const p = s.preparations[id],
    row = originalRows.find((r) => r.id === rowId);
  if (!p || !row || row.sourceId !== p.sourceId)
    throw Error("Movimentação indisponível neste extrato.");
  if (s.imported.includes(p.sourceId))
    throw Error(
      "Este extrato já foi importado. Edite as informações no Financeiro.",
    );
  validateEdit(row, patch);
  return {
    ...s,
    preparations: {
      ...s.preparations,
      [id]: {
        ...p,
        edits: { ...p.edits, [rowId]: { ...p.edits[rowId], ...patch } },
        reviewed: false,
        corrected: true,
      },
    },
  };
}
export function reviewPreparation(s: FinanceState, id: string): FinanceState {
  if (preparationDifference(s, id) !== 0)
    throw Error("Corrija a diferença de valores antes de confirmar a revisão.");
  return {
    ...s,
    preparations: {
      ...s.preparations,
      [id]: { ...s.preparations[id], reviewed: true },
    },
  };
}
export function importProblem(s: FinanceState, id: string): string {
  const p = s.preparations[id];
  if (!p) return "Este documento não gera movimentações bancárias.";
  if (s.imported.includes(p.sourceId))
    return "Já importado. Os registros existentes serão mantidos.";
  if (preparationDifference(s, id) !== 0)
    return `Diferença de ${e1.money(preparationDifference(s, id))}. Corrija os valores na revisão.`;
  if (p.corrected && !p.reviewed)
    return "Confirme a revisão dos dados corrigidos.";
  if (!s.clients.some((c) => c.id === p.companyId))
    return "Selecione a empresa.";
  if (
    !s.accounts.some((a) => a.id === p.accountId && a.companyId === p.companyId)
  )
    return "Selecione ou adicione a conta bancária.";
  const src = sourceTemplates.find((f) => f.id === p.sourceId)!;
  if (
    originalRows.some((r) => r.sourceId === src.id && r.transfer) &&
    (p.companyId !== src.companyId || p.accountId !== src.accountId)
  )
    return "Este extrato tem transferências conhecidas. Mantenha a empresa e a conta indicadas no original.";
  if (
    statementsFor(s).some(
      (f) =>
        f.accountId === p.accountId && f.from <= src.to && f.to >= src.from,
    )
  )
    return "Há outro extrato desta conta nas mesmas datas. Confira os arquivos em Documentos antes de importar.";
  if (
    statementsFor(s).some(
      (f) =>
        f.accountId === p.accountId &&
        ((nextDate(f.to) === src.from && f.closing !== src.opening) ||
          (nextDate(src.to) === f.from && src.closing !== f.opening)),
    )
  )
    return "Os saldos não dão continuidade aos extratos desta conta. Confira a conta de destino e os originais antes de importar.";
  return "";
}
export function incorporate(s: FinanceState, ids: string[]) {
  let state = s;
  const added: string[] = [],
    duplicates: string[] = [],
    blocked: string[] = [];
  let movementCount = 0;
  for (const id of [...new Set(ids)]) {
    const p = state.preparations[id];
    if (p && state.imported.includes(p.sourceId)) {
      duplicates.push(id);
      continue;
    }
    if (importProblem(state, id)) {
      blocked.push(id);
      continue;
    }
    const prep = p!,
      edits = { ...state.edits },
      history = [...state.history];
    for (const [rowId, patch] of Object.entries(prep.edits)) {
      edits[rowId] = { ...edits[rowId], ...patch };
      history.push({
        id: crypto.randomUUID(),
        movementId: rowId,
        at: new Date().toISOString(),
        before: state.edits[rowId],
        after: edits[rowId],
        action: "Correção revisada antes da importação",
      });
    }
    state = archiveFiles(
      {
        ...state,
        edits,
        history,
        imported: [...state.imported, prep.sourceId],
        placements: {
          ...state.placements,
          [prep.sourceId]: {
            companyId: prep.companyId,
            accountId: prep.accountId,
          },
        },
        files: state.files.map((f) =>
          f.id === id ? { ...f, companyId: prep.companyId } : f,
        ),
      },
      [id],
    );
    added.push(id);
    movementCount += preparationRows(state, id).length;
  }
  return { state, added, duplicates, blocked, movementCount };
}
export function addAccount(
  s: FinanceState,
  companyId: string,
  bank: string,
  number: string,
) {
  if (
    !s.clients.some((c) => c.id === companyId) ||
    !bank.trim() ||
    !number.trim()
  )
    throw Error("Informe a empresa, o banco e o número da conta.");
  const existing = s.accounts.find(
    (a) =>
      a.companyId === companyId &&
      normalize(a.bank) === normalize(bank.trim()) &&
      a.number === number.trim(),
  );
  if (existing) return { state: s, accountId: existing.id };
  const accountId = crypto.randomUUID();
  return {
    state: {
      ...s,
      accounts: [
        ...s.accounts,
        {
          id: accountId,
          companyId,
          bank: bank.trim(),
          number: number.trim(),
          name: "Conta corrente",
          initial: 0,
          color: "#356d5b",
        },
      ],
    },
    accountId,
  };
}
export function identifyFile(
  s: FinanceState,
  id: string,
  patch: Partial<Pick<LabFile, "kind" | "companyId" | "month">>,
): FinanceState {
  const file = s.files.find((f) => f.id === id)!;
  if (file.sourceId && s.imported.includes(file.sourceId))
    throw Error(
      "O extrato importado mantém a identificação usada no Financeiro.",
    );
  const preparations = { ...s.preparations };
  if (patch.kind && patch.kind !== "statement") delete preparations[id];
  else if (preparations[id] && patch.companyId !== undefined)
    preparations[id] = {
      ...preparations[id],
      companyId: patch.companyId,
      accountId:
        patch.companyId === preparations[id].companyId
          ? preparations[id].accountId
          : "",
    };
  return {
    ...s,
    preparations,
    files: s.files.map((f) => (f.id === id ? { ...f, ...patch } : f)),
  };
}
