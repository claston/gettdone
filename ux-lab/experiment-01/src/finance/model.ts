export const FINANCE_KEY = "ofx-ux-lab-e1-v1";
export const companies = [
  {
    id: "aurora",
    name: "Café Aurora",
    initials: "CA",
    sector: "Cafeteria e alimentos",
  },
  {
    id: "forma",
    name: "Estúdio Forma",
    initials: "EF",
    sector: "Arquitetura e design",
  },
  {
    id: "flora",
    name: "Flora Botânica",
    initials: "FB",
    sector: "Comércio de flores e plantas",
  },
];
export const months = [
  "2026-06",
  "2026-07",
  "2026-08",
  "2026-09",
  "2026-10",
  "2026-11",
];
export const accounts = companies.flatMap((c, i) => [
  {
    id: `${c.id}-1`,
    companyId: c.id,
    bank: "Banco Jardim",
    number: `108${i + 1}-1`,
    name: "Conta corrente",
    initial: 2_700_000 + i * 650_000,
    color: "#317260",
  },
  {
    id: `${c.id}-2`,
    companyId: c.id,
    bank: "Banco Vértice",
    number: `204${i + 1}-8`,
    name: "Conta digital",
    initial: 840_000 + i * 340_000,
    color: "#5877af",
  },
]);
export type Account = (typeof accounts)[number];
export const categories = [
  "Recebimentos de clientes",
  "Vendas por cartão",
  "Aportes dos sócios",
  "Fornecedores",
  "Pessoal",
  "Aluguel",
  "Serviços",
  "Tarifas bancárias",
  "Tributos",
];
export type Movement = {
  id: string;
  companyId: string;
  accountId: string;
  sourceId: string;
  date: string;
  description: string;
  originalDescription: string;
  counterparty: string;
  category: string;
  amount: number;
  originalAmount: number;
  balance: number;
  transfer: boolean;
  reference: string;
  document?: string;
  note: string;
};
export type Statement = {
  id: string;
  accountId: string;
  companyId: string;
  from: string;
  to: string;
  opening: number;
  closing: number;
  name: string;
  format: "PDF" | "OFX";
};
export type Context = {
  companyId: string;
  from: string;
  to: string;
  accountIds: string[];
};
export type Direction =
  | "all"
  | "in"
  | "out"
  | "external-in"
  | "external-out"
  | "transfer"
  | "transfer-in"
  | "transfer-out";
export type Group = "none" | "category" | "account" | "counterparty" | "month";
export type TableFilter = {
  query: string;
  direction: Direction;
  category: string;
  min: string;
  max: string;
  group: Group;
  sort: "date" | "description" | "counterparty" | "amount";
  order: "asc" | "desc";
  columns: string[];
  pageSize: number;
};
export type Edit = Partial<
  Pick<
    Movement,
    "description" | "counterparty" | "category" | "amount" | "note"
  >
>;
export type History = {
  id: string;
  movementId: string;
  at: string;
  before?: Edit;
  after?: Edit;
  undone?: boolean;
  action: string;
};
export type FinanceView =
  "movements" | "overview" | "accounts" | "statements" | "monthly";
export type FinanceState = {
  imported: string[];
  edits: Record<string, Edit>;
  history: History[];
  context: Context;
  table: TableFilter;
  views: { a: FinanceView; b: FinanceView };
};
export const money = (value: number) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(
    value / 100,
  );
export const numericMoney = (value: number) =>
  new Intl.NumberFormat("pt-BR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value / 100);
export const dateLabel = (date: string) => date.split("-").reverse().join("/");
export const monthLabel = (month: string, short = false) =>
  new Intl.DateTimeFormat("pt-BR", {
    month: short ? "short" : "long",
    year: short ? undefined : "numeric",
    timeZone: "UTC",
  })
    .format(new Date(`${month}-15T12:00:00Z`))
    .replace(".", "");
export const endOfMonth = (month: string) =>
  `${month}-${new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate()}`;
const nextDate = (date: string) =>
  new Date(new Date(`${date}T12:00:00Z`).getTime() + 86400000)
    .toISOString()
    .slice(0, 10);
const previousDate = (date: string) =>
  new Date(new Date(`${date}T12:00:00Z`).getTime() - 86400000)
    .toISOString()
    .slice(0, 10);
export const accountLabel = (id: string) => {
  const a = accounts.find((a) => a.id === id)!;
  return `${a.bank} · ${a.number}`;
};
export const companyName = (id: string) =>
  companies.find((c) => c.id === id)?.name ?? "";
export const categoryLabel = (row: Movement) =>
  row.transfer ? "Transferência entre contas" : row.category || "Sem categoria";
const normalize = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("pt-BR");
export function parseMoney(value: string) {
  const n = value.trim().replace(/R\$/gi, "").replace(/\s/g, "");
  if (!/^-?(?:\d{1,3}(?:\.\d{3})*|\d+)(?:,\d{1,2})?$/.test(n)) return NaN;
  return Math.round(Number(n.replaceAll(".", "").replace(",", ".")) * 100);
}

function makeSeed() {
  const movements: Movement[] = [];
  const sources: Statement[] = [];
  for (const account of accounts) {
    const ci = companies.findIndex((c) => c.id === account.companyId);
    const ai = account.id.endsWith("-1") ? 0 : 1;
    let balance = account.initial;
    months.forEach((month, mi) => {
      const days = Number(endOfMonth(month).slice(-2));
      const provisional: Movement[] = [];
      for (let i = 0; i < 36; i++) {
        const credit = i % 6 < 3;
        const codes = [
          "Recebimentos de clientes",
          "Vendas por cartão",
          "Recebimentos de clientes",
          "Fornecedores",
          "Serviços",
          "Tributos",
        ];
        const payees =
          ci === 0
            ? [
                "Mercado da Praça",
                "Rede Velo",
                "Cliente balcão",
                "Torrefação Serra Alta",
                "Ateliê de Serviços",
                "Arrecadação municipal",
              ]
            : ci === 1
              ? [
                  "Construtora Horizonte",
                  "Rede Velo",
                  "Clínica Bem Viver",
                  "Gráfica Traço",
                  "Licenças Studio",
                  "Arrecadação municipal",
                ]
              : [
                  "Jardins do Vale",
                  "Rede Velo",
                  "Mercado das Flores",
                  "Vasos & Raízes",
                  "Transportes Norte",
                  "Arrecadação municipal",
                ];
        let amount = credit
          ? 90_000 +
            ((i * 17977 + ci * 12000 + mi * 24037 + ai * 7343) % 250_000)
          : -(
              20_000 +
              ((i * 11971 + mi * 23783 + ci * 7489 + ai * 5211) % 160_000)
            );
        if (!credit && mi === 2) amount = Math.round(amount * 1.45);
        let category = codes[i % 6],
          counterparty = payees[i % 6];
        if (i === 21 && ai === 0) {
          amount = -(650_000 + ci * 95000);
          category = "Pessoal";
          counterparty = "Folha de pagamento";
        }
        if (i === 27 && ai === 0) {
          amount = -(420_000 + ci * 40000);
          category = "Aluguel";
          counterparty = "Imobiliária Centro";
        }
        if (i === 33) {
          amount = -8990;
          category = "Tarifas bancárias";
          counterparty = account.bank;
        }
        if (i === 0 && mi === 0 && ai === 0) {
          amount = 1_200_000;
          category = "Aportes dos sócios";
          counterparty = "Marina Alves";
        }
        if (ci === 0 && ai === 0 && i === 7) {
          amount = -125000;
          category = "Fornecedores";
          counterparty = "Papelaria Ponto & Linha";
        }
        const date = `${month}-${String(Math.min(days, Math.floor((i * days) / 36) + 1)).padStart(2, "0")}`;
        const reference = `${String(730000 + ci * 10000 + ai * 5000 + mi * 100 + i)}`;
        const description = `${amount > 0 ? (i % 6 === 1 ? "CRÉD. CARTÕES" : "PIX RECEBIDO") : i === 33 ? "TARIFA PACOTE" : "PAGAMENTO PIX"} ${counterparty.toUpperCase()} ${reference}`;
        provisional.push({
          id: `${account.id}-${month}-${i}`,
          accountId: account.id,
          companyId: account.companyId,
          sourceId: "",
          date,
          description,
          originalDescription: description,
          counterparty: i % 13 === 9 ? "" : counterparty,
          category: i % 9 === 8 ? "" : category,
          amount,
          originalAmount: amount,
          balance: 0,
          transfer: false,
          reference,
          note: "",
          ...(ci === 0 && ai === 0 && i === 7 && mi === 5
            ? { document: "NF 0418 · Papelaria Ponto & Linha" }
            : {}),
        });
      }
      const transfer = ai === 0 ? -450000 - mi * 25000 : 450000 + mi * 25000;
      provisional.push({
        id: `${account.id}-${month}-transfer`,
        companyId: account.companyId,
        accountId: account.id,
        sourceId: "",
        date: `${month}-15`,
        description: "TRANSFERÊNCIA ENTRE CONTAS DE MESMA TITULARIDADE",
        originalDescription: "TRANSFERÊNCIA ENTRE CONTAS DE MESMA TITULARIDADE",
        counterparty: companyName(account.companyId),
        category: "",
        amount: transfer,
        originalAmount: transfer,
        balance: 0,
        transfer: true,
        reference: `TRF-${account.companyId}-${month}`,
        note: "",
      });
      provisional.sort(
        (a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id),
      );
      const ranges =
        account.id === "forma-2" && month === "2026-08"
          ? [
              [`${month}-01`, `${month}-15`],
              [`${month}-16`, endOfMonth(month)],
            ]
          : [[`${month}-01`, endOfMonth(month)]];
      for (const [from, to] of ranges) {
        const id = `${account.id}_${from}_${to}`;
        const opening = balance;
        const rows = provisional.filter((r) => r.date >= from && r.date <= to);
        for (const r of rows) {
          r.sourceId = id;
          balance += r.amount;
          r.balance = balance;
          movements.push(r);
        }
        const format = ai === 0 ? "PDF" : "OFX";
        sources.push({
          id,
          accountId: account.id,
          companyId: account.companyId,
          from,
          to,
          opening,
          closing: balance,
          format,
          name: `${account.companyId}_${ai === 0 ? "jardim" : "vertice"}_${from}_${to.slice(-2)}.${format.toLowerCase()}`,
        });
      }
    });
  }
  const missing = sources
    .filter(
      (s) =>
        (s.accountId === "forma-2" && s.from === "2026-08-16") ||
        (s.accountId === "flora-2" && s.from === "2026-11-01"),
    )
    .map((s) => s.id);
  return { movements, sources, missing };
}
export const seed = makeSeed();
export const rawMovements = seed.movements;
export const statements = seed.sources;
export const emptyFilter = (): TableFilter => ({
  query: "",
  direction: "all",
  category: "",
  min: "",
  max: "",
  group: "none",
  sort: "date",
  order: "desc",
  columns: ["counterparty", "category", "account"],
  pageSize: 50,
});
export const contextFor = (companyId: string, month?: string): Context => ({
  companyId,
  from: month ? `${month}-01` : "2026-06-01",
  to: month ? endOfMonth(month) : "2026-11-30",
  accountIds: [],
});
export const initialFinance = (): FinanceState => ({
  imported: statements
    .filter((s) => !seed.missing.includes(s.id))
    .map((s) => s.id),
  edits: {},
  history: [],
  context: contextFor("aurora"),
  table: emptyFilter(),
  views: { a: "movements", b: "overview" },
});
export const scopedAccounts = (ctx: Context) =>
  accounts.filter(
    (a) =>
      a.companyId === ctx.companyId &&
      (!ctx.accountIds.length || ctx.accountIds.includes(a.id)),
  );
export const effectiveRow = (s: FinanceState, r: Movement): Movement => ({
  ...r,
  ...s.edits[r.id],
});
export const allRows = (s: FinanceState) =>
  rawMovements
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
export function totals(rows: Movement[]) {
  return rows.reduce(
    (t, r) => {
      t.net += r.amount;
      if (r.amount > 0) {
        t.inflow += r.amount;
        if (r.transfer) t.transferIn += r.amount;
        else t.externalIn += r.amount;
      } else {
        t.outflow -= r.amount;
        if (r.transfer) t.transferOut -= r.amount;
        else t.externalOut -= r.amount;
      }
      return t;
    },
    {
      inflow: 0,
      outflow: 0,
      externalIn: 0,
      externalOut: 0,
      transferIn: 0,
      transferOut: 0,
      net: 0,
    },
  );
}
export function coverage(s: FinanceState, ctx: Context) {
  const gaps: { accountId: string; from: string; to: string }[] = [];
  for (const a of scopedAccounts(ctx)) {
    const sources = statements
      .filter(
        (f) =>
          s.imported.includes(f.id) &&
          f.accountId === a.id &&
          f.from <= ctx.to &&
          f.to >= ctx.from,
      )
      .sort((a, b) => a.from.localeCompare(b.from));
    let cursor = ctx.from;
    for (const f of sources) {
      if (f.from > cursor)
        gaps.push({ accountId: a.id, from: cursor, to: previousDate(f.from) });
      if (f.to >= cursor) cursor = nextDate(f.to);
    }
    if (cursor <= ctx.to)
      gaps.push({ accountId: a.id, from: cursor, to: ctx.to });
  }
  return { complete: !gaps.length, gaps };
}
export function position(s: FinanceState, ctx: Context) {
  const rows = rowsFor(s, ctx);
  const sourceRows = rawMovements;
  const accountPositions = scopedAccounts(ctx).map((a) => {
    const available = statements.filter(
      (f) => f.accountId === a.id && s.imported.includes(f.id),
    );
    const first = available.find((f) => f.from <= ctx.from && f.to >= ctx.from);
    const last = available.find((f) => f.from <= ctx.to && f.to >= ctx.to);
    const opening = first
      ? first.opening +
        sourceRows
          .filter((r) => r.sourceId === first.id && r.date < ctx.from)
          .reduce((n, r) => n + r.originalAmount, 0)
      : null;
    const closing = last
      ? last.opening +
        sourceRows
          .filter((r) => r.sourceId === last.id && r.date <= ctx.to)
          .reduce((n, r) => n + r.originalAmount, 0)
      : null;
    const complete = coverage(s, { ...ctx, accountIds: [a.id] }).complete;
    const t = totals(rows.filter((r) => r.accountId === a.id));
    const calculated = complete && opening !== null ? opening + t.net : null;
    return {
      account: a,
      opening,
      closing,
      calculated,
      difference:
        calculated !== null && closing !== null ? calculated - closing : null,
      complete,
      totals: t,
      first,
      last,
    };
  });
  const sum = (field: "opening" | "closing" | "calculated") =>
    accountPositions.some((p) => p[field] === null)
      ? null
      : accountPositions.reduce((n, p) => n + p[field]!, 0);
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
    complete: accountPositions.every((p) => p.complete),
    totals: totals(rows),
  };
}
export const monthContexts = (ctx: Context) =>
  months
    .filter((m) => `${m}-01` <= ctx.to && endOfMonth(m) >= ctx.from)
    .map((m) => ({
      ...ctx,
      from: ctx.from > `${m}-01` ? ctx.from : `${m}-01`,
      to: ctx.to < endOfMonth(m) ? ctx.to : endOfMonth(m),
    }));
export function selectRows(rows: Movement[], filter: Partial<TableFilter>) {
  const min = filter.min ? parseMoney(filter.min) : null,
    max = filter.max ? parseMoney(filter.max) : null;
  const query = normalize(filter.query ?? "").trim();
  const found = rows.filter((r) => {
    const d = filter.direction;
    if (
      (d === "in" && r.amount <= 0) ||
      (d === "out" && r.amount >= 0) ||
      (d === "external-in" && (r.amount <= 0 || r.transfer)) ||
      (d === "external-out" && (r.amount >= 0 || r.transfer)) ||
      (d === "transfer" && !r.transfer) ||
      (d === "transfer-in" && (!r.transfer || r.amount <= 0)) ||
      (d === "transfer-out" && (!r.transfer || r.amount >= 0))
    )
      return false;
    if (filter.category && categoryLabel(r) !== filter.category) return false;
    if (min !== null && (!Number.isFinite(min) || Math.abs(r.amount) < min))
      return false;
    if (max !== null && (!Number.isFinite(max) || Math.abs(r.amount) > max))
      return false;
    return (
      !query ||
      normalize(
        [
          r.description,
          r.originalDescription,
          r.counterparty,
          r.date,
          dateLabel(r.date),
          numericMoney(r.amount),
          numericMoney(r.amount).replaceAll(".", ""),
          r.reference,
          categoryLabel(r),
          accountLabel(r.accountId),
        ].join(" "),
      ).includes(query)
    );
  });
  const key = filter.sort ?? "date";
  const sign = filter.order === "asc" ? 1 : -1;
  return found.sort(
    (a, b) =>
      sign *
        (key === "amount"
          ? a.amount - b.amount
          : a[key].localeCompare(b[key], "pt-BR")) || a.id.localeCompare(b.id),
  );
}
export function groupRows(rows: Movement[], group: Group) {
  const map = new Map<string, Movement[]>();
  for (const r of rows) {
    const key =
      group === "category"
        ? categoryLabel(r)
        : group === "account"
          ? accountLabel(r.accountId)
          : group === "counterparty"
            ? r.counterparty || "Não identificada"
            : group === "month"
              ? r.date.slice(0, 7)
              : "Movimentações";
    map.set(key, [...(map.get(key) ?? []), r]);
  }
  return [...map]
    .sort(([a], [b]) => a.localeCompare(b, "pt-BR"))
    .map(([key, rows]) => ({
      key,
      label: group === "month" ? monthLabel(key) : key,
      rows,
      totals: totals(rows),
    }));
}
export function importStatements(s: FinanceState, ids: string[]) {
  const valid = [...new Set(ids)].filter((id) =>
    statements.some((f) => f.id === id),
  );
  const added = valid.filter((id) => !s.imported.includes(id));
  return {
    state: { ...s, imported: [...s.imported, ...added] },
    added,
    duplicates: valid.filter((id) => s.imported.includes(id)),
    count: rawMovements.filter((r) => added.includes(r.sourceId)).length,
  };
}
export function updateMovement(
  s: FinanceState,
  id: string,
  patch: Edit,
): FinanceState {
  const row = rawMovements.find((r) => r.id === id);
  if (!row || !s.imported.includes(row.sourceId))
    throw new Error("Movimentação não disponível neste extrato.");
  if (
    patch.amount !== undefined &&
    (!Number.isSafeInteger(patch.amount) ||
      patch.amount === 0 ||
      Math.abs(patch.amount) > 1_000_000_000)
  )
    throw new Error(
      "Informe um valor diferente de zero, com até duas casas decimais.",
    );
  if (
    row.transfer &&
    patch.amount !== undefined &&
    patch.amount !== row.originalAmount
  )
    throw new Error(
      "O valor desta transferência conhecida deve permanecer igual ao original.",
    );
  if (patch.description !== undefined && !patch.description.trim())
    throw new Error("Informe uma descrição para a consulta.");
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
        action: "Informações atualizadas",
      },
    ],
  };
}
export function undoEdit(s: FinanceState, id: string): FinanceState {
  const last = [...s.history]
    .reverse()
    .find(
      (h) =>
        h.movementId === id &&
        !h.undone &&
        h.action === "Informações atualizadas",
    );
  if (!last) return s;
  const edits = { ...s.edits };
  if (last.before) edits[id] = last.before;
  else delete edits[id];
  return {
    ...s,
    edits,
    history: [
      ...s.history.map((h) => (h.id === last.id ? { ...h, undone: true } : h)),
      {
        id: crypto.randomUUID(),
        movementId: id,
        at: new Date().toISOString(),
        action: "Última alteração desfeita",
      },
    ],
  };
}
