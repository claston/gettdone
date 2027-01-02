"use client";
import {
  Fragment,
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Search, Plus, ExternalLink, RotateCcw, Trash2, ChevronUp, ChevronDown } from "lucide-react";
import {
  filterTransactions,
  hasFieldNotice,
  formatCurrency,
  transactionHasState,
} from "@/domain/workspace";
import type {
  Conversion,
  Transaction,
  TransactionField,
  TransactionDraft,
  TransactionFilter,
} from "@/domain/workspace";
import { TransactionDialog } from "./transaction-dialog";
import { BalanceReviewNotice, TransactionReviewNote } from "./balance-review";
import {
  accountLabel,
  fieldMarker,
  ofxReviewNotices,
  onlyHistoryUncertain,
  onlyTextUncertain,
  visibleRowWarnings,
  warningTargets,
  reviewWarningText,
} from "@/domain/review-warnings";
import { usePageSync } from "./use-page-sync";
import {
  sourceLocation,
  transactionAtReadingPosition,
  transactionRegions,
  type PdfReadingPosition,
  type SourceSelectionOptions,
} from "./source-location";

const EditableCell = memo(function EditableCell({
  transaction,
  field,
  onCommit,
}: {
  transaction: Transaction;
  field: TransactionField;
  onCommit(
    transactionId: string,
    field: TransactionField,
    value: string,
  ): string | null;
}) {
  const targets = warningTargets(transaction, field);
  const highlighted = transaction.warningTypes?.length
    ? targets.length > 0 && transactionHasState(transaction, "SUSPECTED") && transaction.fieldStates[field] !== "EDITED"
    : !transaction.isDeleted && transaction.fieldStates[field] === "SUSPECTED";
  const hint = targets.length ? reviewWarningText(targets) : undefined;
  const marker = highlighted && !(field === "description" && onlyHistoryUncertain(transaction))
    ? fieldMarker(targets) : null;
  const rawValue = transaction[field];
  const formatted =
    typeof rawValue === "number" ? formatCurrency(rawValue) : (rawValue ?? "");
  const [value, setValue] = useState(String(formatted));
  const [previousFormatted, setPreviousFormatted] = useState(String(formatted));
  const [error, setError] = useState<string | null>(null);

  if (String(formatted) !== previousFormatted) {
    setPreviousFormatted(String(formatted));
    if (String(formatted) !== value) setValue(String(formatted));
  }

  const commit = (nextValue: string) => {
    const validationError = onCommit(transaction.id, field, nextValue);
    setError(validationError);
  };

  return (
    <div className="editable-wrap" data-wide={
      typeof rawValue === "number" && (formatted.length > (highlighted ? 9 : 11)) || undefined
    }>
      <input
        data-reading={highlighted && onlyTextUncertain(targets) || undefined}
        aria-label={`${{ date: "Data", description: "Descrição", documentNumber: "Documento", credit: "Crédito", debit: "Débito", balance: "Saldo" }[field]} de ${transaction.description}`}
        maxLength={field === "documentNumber" ? 1024 : undefined}
        readOnly={field === "balance" || transaction.isDeleted}
        className={`${highlighted ? "is-suspected" : ""} ${transaction.fieldStates[field] === "EDITED" ? "is-edited" : ""} ${error ? "is-invalid" : ""}`}
        value={value}
        onChange={(event) => {
          const nextValue = event.target.value;
          setValue(nextValue);
          if (field === "description") commit(nextValue);
        }}
        onBlur={() =>
          field !== "description" && field !== "balance" && commit(value)
        }
        aria-invalid={Boolean(error)}
        aria-describedby={targets.length || highlighted ? `review-${transaction.id}` : undefined}
        title={error ?? hint}
      />
      {marker && (
        <span className="field-marker" aria-hidden="true" data-marker={marker}>
          {marker}
        </span>
      )}
    </div>
  );
});

export function TransactionGrid({
  conversion,
  onUpdate,
  onAdd,
  onRemove,
  onRestore,
  groupByPage,
  onGroupChange,
  onSourcePage,
  onLocateTransaction,
  locatedTransactionId,
  readingPosition,
  followPdf: followPdfRequested = true,
  onClearSource,
  filterValue,
  onFilterChange,
  onSelectTransaction,
  onEditingChange,
  syncPaused = false,
  selectedFromPdf = false,
  activePage,
  addDisabled = false,
  onRequestRemove,
}: {
  conversion: Conversion;
  onUpdate(
    transactionId: string,
    field: TransactionField,
    value: string,
  ): string | null;
  onAdd(draft: TransactionDraft): void;
  onRemove(transactionId: string): void;
  onRestore(transactionId: string): void;
  groupByPage: boolean;
  onGroupChange(value: boolean): void;
  onSourcePage(page: number): void;
  onLocateTransaction(
    transactionId: string,
    options?: SourceSelectionOptions,
  ): void;
  locatedTransactionId?: string;
  readingPosition?: PdfReadingPosition;
  followPdf?: boolean;
  onClearSource?(): void;
  filterValue?: TransactionFilter;
  onFilterChange?(value: TransactionFilter): void;
  onSelectTransaction?(id: string, editing?: boolean): void;
  onEditingChange?(editing: boolean): void;
  syncPaused?: boolean;
  selectedFromPdf?: boolean;
  activePage: number | null;
  addDisabled?: boolean;
  onRequestRemove?(transactionId: string): void;
}) {
  const updateRef = useRef(onUpdate);
  useLayoutEffect(() => {
    updateRef.current = onUpdate;
  }, [onUpdate]);
  const commitField = useCallback(
    (...args: Parameters<typeof onUpdate>) => updateRef.current(...args),
    [],
  );
  const [localFilter, setLocalFilter] = useState<TransactionFilter>("ALL");
  const filter = filterValue ?? localFilter;
  const setFilter = (value: TransactionFilter) =>
    onFilterChange ? onFilterChange(value) : setLocalFilter(value);
  const [adding, setAdding] = useState(false);
  const scroll = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const rowElements = useRef(new Map<string, HTMLTableRowElement>());
  const visible = useMemo(
    () => filterTransactions(conversion.transactions, filter),
    [conversion.transactions, filter],
  );
  const userScrolling = useRef(false);
  const editing = useRef(false);
  const hoverTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const scrollFrame = useRef<number | null>(null);
  const pointer = useRef<{ x: number; y: number; id: string } | null>(null);
  const cancelHover = useCallback(() => {
    if (hoverTimer.current !== null) clearTimeout(hoverTimer.current);
    hoverTimer.current = null;
  }, []);
  useEffect(() => {
    cancelHover();
    pointer.current = null;
    userScrolling.current = false;
  }, [visible, groupByPage, cancelHover, syncPaused]);
  useEffect(() => {
    if (
      locatedTransactionId &&
      !visible.some((row) => row.id === locatedTransactionId)
    )
      onClearSource?.();
  }, [visible, locatedTransactionId, onClearSource]);
  useEffect(
    () => () => {
      cancelHover();
      if (scrollFrame.current !== null)
        cancelAnimationFrame(scrollFrame.current);
    },
    [cancelHover],
  );
  useEffect(() => {
    if (!scroll.current || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      userScrolling.current = false;
      cancelHover();
    });
    observer.observe(scroll.current);
    return () => observer.disconnect();
  }, [cancelHover]);
  // Clearing a highlight can re-enable PDF following. Ignore the last reading
  // position until the viewer moves again instead of jumping back to that row.
  const [clearedSource, setClearedSource] = useState<{
    page: number;
    position?: PdfReadingPosition;
  }>();
  const followPdf = followPdfRequested && !(
    !locatedTransactionId &&
    clearedSource && clearedSource.page === activePage &&
    clearedSource.position === readingPosition
  );
  const belongsToPage = (row: Transaction) =>
    row.sourcePage === activePage ||
    transactionRegions(row).some((region) => region.page === activePage);
  const located = visible.find(
    (row) =>
      row.id === locatedTransactionId &&
      (selectedFromPdf || belongsToPage(row)),
  );
  const readingTarget =
    !selectedFromPdf && readingPosition && readingPosition.page === activePage
      ? transactionAtReadingPosition(visible, readingPosition)
      : undefined;
  const targetId =
    (followPdf ? readingTarget?.id : undefined) ??
    located?.id ??
    visible.find(belongsToPage)?.id;
  const follow = useCallback((id: string) => {
    const row = rowElements.current.get(id);
    const container = scroll.current;
    if (!row || !container) return;
    userScrolling.current = false;
    container.scrollTop +=
      row.getBoundingClientRect().top -
      container.getBoundingClientRect().top -
      32;
  }, []);
  const sync = usePageSync(
    activePage,
    targetId,
    follow,
    followPdf && !syncPaused,
  );
  useEffect(() => {
    if (
      followPdf &&
      !syncPaused &&
      !sync.editing &&
      readingTarget &&
      readingTarget.id !== locatedTransactionId
    )
      onLocateTransaction(readingTarget.id, { origin: "pdf", scroll: false });
  }, [
    followPdf,
    syncPaused,
    sync.editing,
    readingTarget,
    locatedTransactionId,
    onLocateTransaction,
  ]);
  useEffect(() => {
    if (
      followPdf &&
      !syncPaused &&
      !sync.editing &&
      readingPosition?.page === activePage &&
      !readingTarget &&
      locatedTransactionId
    )
      onClearSource?.();
  }, [
    followPdf,
    syncPaused,
    sync.editing,
    readingPosition,
    activePage,
    readingTarget,
    locatedTransactionId,
    onClearSource,
  ]);
  const startUserScroll = () => {
    cancelHover();
    userScrolling.current = true;
  };
  const onGridScroll = () => {
    if (
      !userScrolling.current ||
      editing.current ||
      syncPaused ||
      activePage === null ||
      scrollFrame.current !== null
    )
      return;
    scrollFrame.current = requestAnimationFrame(() => {
      scrollFrame.current = null;
      const container = scroll.current;
      if (!container || !userScrolling.current || editing.current) return;
      const bounds = container.getBoundingClientRect();
      const bottom =
        container.scrollTop > 0 &&
        container.scrollTop + container.clientHeight >=
          container.scrollHeight - 1;
      const line = bottom
        ? bounds.bottom
        : bounds.top + Math.min(120, container.clientHeight * 0.2);
      let selected: string | undefined;
      let distance = Infinity;
      for (const row of visible) {
        const element = rowElements.current.get(row.id);
        if (!element || !sourceLocation(row)) continue;
        const rect = element.getBoundingClientRect();
        if (rect.bottom < bounds.top || rect.top > bounds.bottom) continue;
        const candidate = Math.abs(rect.top + rect.height / 2 - line);
        if (candidate < distance) {
          distance = candidate;
          selected = row.id;
        }
      }
      if (selected && selected !== locatedTransactionId)
        onLocateTransaction(selected, { origin: "grid", scroll: true });
    });
  };
  const hasPageRows = conversion.transactions.some(belongsToPage);
  const multipleStatements =
    new Set(
      conversion.transactions
        .map((row) => row.statementAccount?.blockId)
        .filter(Boolean),
    ).size > 1;
  const groups = groupByPage
    ? Array.from(new Set(visible.map((row) => row.sourcePage ?? null)))
        .sort((a, b) => (a ?? Infinity) - (b ?? Infinity))
        .map((page) => ({
          page,
          rows: visible.filter((row) => (row.sourcePage ?? null) === page),
        }))
    : [{ page: null, rows: visible }];
  const normalize = (value: string) =>
    value
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLocaleLowerCase("pt-BR");
  const search = normalize(query.trim());
  const matchId = search
    ? groups
        .flatMap((group) => group.rows)
        .find((row) => normalize(row.description).includes(search))?.id
    : undefined;
  useEffect(() => {
    if (matchId && !sync.editing) {
      userScrolling.current = false;
      rowElements.current
        .get(matchId)
        ?.scrollIntoView?.({ block: "center", behavior: "smooth" });
    }
  }, [matchId, groupByPage, sync.editing]);
  const referenceRows = useMemo(() => {
    const rows = new Map<string, Transaction | null>();
    for (const row of conversion.transactions) {
      if (row.sourcePage == null || row.sourceLine == null || row.isDeleted)
        continue;
      const key = `${row.sourcePage}:${row.sourceLine}`;
      rows.set(key, rows.has(key) ? null : row);
    }
    return rows;
  }, [conversion.transactions]);
  const [currentNotice, setCurrentNotice] = useState<string>();
  const [fullText, setFullText] = useState<{ id: string; value: string }>();
  const notices = groups.flatMap((group) => group.rows.filter(hasFieldNotice));
  const noticeOrder = new Map(notices.map((row, index) => [row.id, index]));
  const noticeIndex = currentNotice ? noticeOrder.get(currentNotice) ?? -1 : -1;
  const jump = (step: number, from = noticeIndex) => {
    const index = from < 0 ? (step > 0 ? 0 : notices.length - 1)
      : (from + step + notices.length) % notices.length;
    const row = notices[index];
    const element = rowElements.current.get(row.id);
    const summary = element?.querySelector<HTMLElement>(".history-inline summary")
      ?? element?.nextElementSibling?.querySelector("summary");
    if (!summary) return;
    cancelHover();
    userScrolling.current = false;
    setCurrentNotice(row.id);
    if (!syncPaused && activePage !== null) {
      if (sourceLocation(row)) {
        setClearedSource(undefined);
        onLocateTransaction(row.id, { origin: "grid", scroll: true });
      } else {
        setClearedSource({ page: activePage, position: readingPosition });
        onClearSource?.();
      }
    }
    summary.focus({ preventScroll: true });
    summary.scrollIntoView?.({ block: "center" });
  };
  const showFullText = (target: EventTarget) => {
    if (!(target instanceof HTMLInputElement)) return;
    const id = target.closest("tr")?.dataset.transactionId;
    setFullText(id && target.scrollWidth > target.clientWidth + 1
      ? { id, value: target.value } : undefined);
  };
  const suspected = conversion.transactions.filter(hasFieldNotice).length;
  const markers = new Set(notices.flatMap((row) =>
    row.warningTypes?.length
      ? visibleRowWarnings(row.warningTypes).map((code) => fieldMarker([code]))
      : ["?"],
  ));
  const edited = conversion.transactions.filter((item) =>
    transactionHasState(item, "EDITED"),
  ).length;

  return (
    <section className="transactions-panel">
      <BalanceReviewNotice conversion={conversion} />
      {ofxReviewNotices(conversion.transactions).map(({ id, text }) => (
        <div key={id} className="page-sync-notice" role="alert">
          {text}
        </div>
      ))}
      {conversion.partialStatement &&
        !(conversion.statementScope && conversion.reviewWarnings?.some((warning) =>
          warning === "undated_grid_excluded" || warning === "post_period_entries")) && (
        <div className="page-sync-notice" role="status">
          Extrato parcial. Os movimentos disponíveis foram convertidos. Confira o período,
          as páginas e os saldos antes de usar os totais. Se o banco informar limite de consulta,
          baixe o extrato consolidado completo.
        </div>
      )}
      <div className="panel-toolbar transactions-toolbar">
        <div className="toolbar-title">
          <span>Lançamentos</span>
          <span className="count-chip">{conversion.transactionCount}</span>
        </div>
        <select
          aria-label="Organizar lançamentos"
          value={groupByPage ? "PAGES" : "CONTINUOUS"}
          onChange={(event) => onGroupChange(event.target.value === "PAGES")}
        >
          <option value="CONTINUOUS">Lista contínua</option>
          <option value="PAGES">Separar por páginas</option>
        </select>
        <label className="transaction-search">
          <Search size={14} aria-hidden="true" />
          <input
            type="search"
            aria-label="Buscar lançamentos"
            placeholder="Buscar texto"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <span className="sr-only" role="status">
            {search
              ? matchId
                ? "Primeira ocorrência localizada"
                : "Nenhuma ocorrência neste filtro"
              : ""}
          </span>
        </label>
        <button
          className="secondary-button small"
          disabled={addDisabled || multipleStatements}
          title={
            multipleStatements
              ? "Para adicionar um lançamento, use um OFX com um único extrato."
              : undefined
          }
          onClick={() => setAdding(true)}
        >
          <Plus size={14} /> Adicionar
        </button>
      </div>
      {activePage != null && !targetId && !sync.editing && (
        <div className="page-sync-notice" role="status">
          {hasPageRows
            ? `Página ${activePage}: nenhum lançamento visível neste filtro`
            : `Página ${activePage}: sem lançamentos associados`}
        </div>
      )}
      <div className="transaction-filters" aria-label="Filtros de lançamentos">
        <button
          className={filter === "ALL" ? "active" : ""}
          aria-pressed={filter === "ALL"}
          onClick={() => setFilter("ALL")}
        >
          Todos <span>{conversion.transactions.length}</span>
        </button>
        <button
          className={filter === "SUSPECTED" ? "active" : ""}
          aria-pressed={filter === "SUSPECTED"}
          onClick={() => setFilter("SUSPECTED")}
        >
          A conferir <span>{suspected}</span>
        </button>
        <button
          className={filter === "EDITED" ? "active" : ""}
          aria-pressed={filter === "EDITED"}
          onClick={() => setFilter("EDITED")}
        >
          Alterados <span>{edited}</span>
        </button>
        {notices.length > 0 && (
          <div className="notice-navigation" role="group" aria-label="Lançamentos a conferir neste filtro">
            {notices.length > 1 && (
              <button type="button" aria-label="Lançamento anterior a conferir" onClick={() => jump(-1)}>
                <ChevronUp size={16} aria-hidden />
              </button>
            )}
            {noticeIndex >= 0 && notices.length > 1 && (
              <span role="status">{noticeIndex + 1} de {notices.length}</span>
            )}
            <button type="button" aria-label={notices.length > 1 ? "Próximo lançamento a conferir" : "Localizar lançamento a conferir"} onClick={() => jump(1)}>
              {notices.length === 1 ? "Localizar" : noticeIndex < 0 && "Próximo"}
              <ChevronDown size={16} aria-hidden />
            </button>
          </div>
        )}
      </div>
      <div
        className="table-scroll"
        ref={scroll}
        onWheel={startUserScroll}
        onTouchStart={startUserScroll}
        onPointerDown={(event) => {
          cancelHover();
          // Clicking a cell/action is not a scrolling gesture. Only direct
          // scrollbar interaction and touch may claim scroll ownership here.
          userScrolling.current = false;
          if (
            event.pointerType === "touch" ||
            event.target === event.currentTarget
          )
            startUserScroll();
        }}
        onScroll={onGridScroll}
        onPointerLeave={() => {
          cancelHover();
          pointer.current = null;
        }}
        onKeyDownCapture={(event) => {
          if (event.altKey && ["ArrowDown", "ArrowUp"].includes(event.key)) {
            const currentRow = (
              event.target as HTMLElement
            ).closest<HTMLTableRowElement>("tr[data-transaction-id]");
            const currentIndex = visible.findIndex(
              (row) => row.id === currentRow?.dataset.transactionId,
            );
            const next =
              visible[currentIndex + (event.key === "ArrowDown" ? 1 : -1)];
            if (currentIndex >= 0 && next) {
              event.preventDefault();
              const inputs = Array.from(currentRow!.querySelectorAll("input"));
              const field = Math.max(
                0,
                inputs.indexOf(event.target as HTMLInputElement),
              );
              const target = rowElements.current
                .get(next.id)
                ?.querySelectorAll<HTMLInputElement>("input")[field];
              target?.focus();
              target?.scrollIntoView({ block: "nearest" });
            }
            return;
          }
          if (
            !editing.current &&
            [
              "ArrowDown",
              "ArrowUp",
              "PageDown",
              "PageUp",
              "Home",
              "End",
              " ",
            ].includes(event.key)
          )
            startUserScroll();
        }}
        onInputCapture={(event) => showFullText(event.target)}
        onFocusCapture={(event) => {
          showFullText(event.target);
          const id = (event.target as HTMLElement).closest<HTMLTableRowElement>(
            "tr[data-transaction-id]",
          )?.dataset.transactionId;
          if (
            id &&
            (event.target as HTMLElement).matches(
              "input, textarea, [contenteditable=true]",
            )
          )
            if (id !== locatedTransactionId) onSelectTransaction?.(id, true);
          if (
            (event.target as HTMLElement).matches(
              "input:not([readonly]), textarea, [contenteditable=true]",
            )
          ) {
            editing.current = true;
            cancelHover();
            sync.setEditing(true);
            onEditingChange?.(true);
          }
        }}
        onBlurCapture={(event) => {
          setFullText(undefined);
          const next = event.relatedTarget as HTMLElement | null;
          if (
            !next ||
            !event.currentTarget.contains(next) ||
            !next.matches(
              "input:not([readonly]), textarea, [contenteditable=true]",
            )
          ) {
            editing.current = false;
            sync.setEditing(false);
            onEditingChange?.(false);
          }
        }}
      >
        <table className="transaction-table" aria-label="Lançamentos extraídos">
          <thead>
            <tr>
              <th>Data</th>
              <th>Descrição</th>
              <th className="document-column">Documento</th>
              <th className="amount-column">Crédito</th>
              <th className="amount-column">Débito</th>
              <th className="amount-column">Saldo</th>
              <th>
                <span className="sr-only">Ações</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {groups.map((group) => (
              <Fragment key={group.page ?? "unknown"}>
                {groupByPage && (
                  <tr className="source-page-heading">
                    <td colSpan={7}>
                      {group.page === null ? (
                        "Sem página de origem · lançamentos manuais ou arquivos anteriores"
                      ) : (
                        <button
                          onClick={() => onSourcePage(group.page!)}
                          aria-label={`Ver página ${group.page} no PDF`}
                        >
                          Página {group.page} <ExternalLink size={12} />
                        </button>
                      )}
                      <span> · {group.rows.length} lanç.</span>
                    </td>
                  </tr>
                )}
                {group.rows.map((transaction) => {
                  const location = sourceLocation(transaction);
                  const reference = referenceRows.get(
                    `${transaction.balanceCheck?.referencePage}:${transaction.balanceCheck?.referenceLine}`,
                  );
                  const hasNote = hasFieldNotice(transaction) ||
                    visibleRowWarnings(transaction.warningTypes ?? []).length > 0;
                  const position = noticeOrder.get(transaction.id);
                  const inlineHistory = onlyHistoryUncertain(transaction);
                  const nextNotice = position != null && notices.length > 1 && (
                    <button
                      type="button"
                      className="notice-next"
                      aria-label={`Próximo aviso após o lançamento ${position + 1} de ${notices.length}`}
                      onClick={() => jump(1, position)}
                    >
                      <ChevronDown size={16} aria-hidden />
                    </button>
                  );
                  const movement = (
                    <tr
                      data-transaction-id={transaction.id}
                      data-source-page={transaction.sourcePage ?? undefined}
                      onClick={(event) => {
                        if (
                          !syncPaused &&
                          (event.target === event.currentTarget ||
                            (event.target as HTMLElement).tagName === "TD")
                        )
                          onSelectTransaction?.(transaction.id);
                      }}
                      aria-current={
                        transaction.id === locatedTransactionId
                          ? "true"
                          : undefined
                      }
                      data-has-note={hasNote || undefined}
                      data-history={inlineHistory || undefined}
                      data-reading={onlyTextUncertain(transaction.warningTypes ?? []) || undefined}
                      ref={(node) => {
                        if (node) rowElements.current.set(transaction.id, node);
                        else rowElements.current.delete(transaction.id);
                      }}
                      className={`${hasFieldNotice(transaction) ? "suspected-row" : ""} ${transaction.isDeleted ? "deleted-row" : ""} ${transaction.id === matchId ? "located-row" : ""} ${transaction.id === locatedTransactionId ? "source-active-row" : ""}`}
                      onPointerMove={(event) => {
                        if (
                          event.pointerType === "touch" ||
                          editing.current ||
                          syncPaused ||
                          activePage === null ||
                          !location
                        )
                          return;
                        const previous = pointer.current;
                        if (
                          previous &&
                          (previous.id === transaction.id ||
                            Math.hypot(
                              previous.x - event.clientX,
                              previous.y - event.clientY,
                            ) < 2)
                        )
                          return;
                        pointer.current = {
                          id: transaction.id,
                          x: event.clientX,
                          y: event.clientY,
                        };
                        cancelHover();
                        hoverTimer.current = setTimeout(() => {
                          if (
                            !editing.current &&
                            transaction.id !== locatedTransactionId
                          )
                            onLocateTransaction(transaction.id, {
                              origin: "grid",
                              scroll: true,
                            });
                        }, 110);
                      }}
                      onPointerLeave={() => {
                        cancelHover();
                        pointer.current = null;
                      }}
                    >
                      <td data-label="Data">
                        <EditableCell
                          transaction={transaction}
                          field="date"
                          onCommit={commitField}
                        />
                      </td>
                      <td data-label="Histórico">
                        <div
                          className={inlineHistory ? "history-edit" : undefined}
                          onFocus={(event) => {
                            if (inlineHistory && event.target.tagName === "SUMMARY")
                              setCurrentNotice(transaction.id);
                          }}
                        >
                          <EditableCell
                            transaction={transaction}
                            field="description"
                            onCommit={commitField}
                          />
                          {inlineHistory && (
                            <TransactionReviewNote
                              inlineHistory
                              transaction={transaction}
                              nextNotice={nextNotice}
                            />
                          )}
                        </div>
                        {transaction.statementAccount && (
                          <small>
                            {accountLabel(transaction.statementAccount)}
                          </small>
                        )}
                        {transaction.isDeleted && (
                          <span className="deleted-badge">Excluído</span>
                        )}
                      </td>
                      <td data-label="Documento">
                        <EditableCell
                          transaction={transaction}
                          field="documentNumber"
                          onCommit={commitField}
                        />
                      </td>
                      <td data-label="Crédito">
                        <EditableCell
                          transaction={transaction}
                          field="credit"
                          onCommit={commitField}
                        />
                      </td>
                      <td data-label="Débito">
                        <EditableCell
                          transaction={transaction}
                          field="debit"
                          onCommit={commitField}
                        />
                      </td>
                      <td data-label="Saldo">
                        <EditableCell
                          transaction={transaction}
                          field="balance"
                          onCommit={commitField}
                        />
                      </td>
                      <td>
                        {transaction.isDeleted ? (
                          <button
                            className="row-action"
                            aria-label={`Restaurar ${transaction.description}`}
                            onClick={() => onRestore(transaction.id)}
                          >
                            <RotateCcw size={14} />
                          </button>
                        ) : (
                          <button
                            className="row-action"
                            aria-label={`Remover ${transaction.description}`}
                            onClick={() =>
                              onRequestRemove
                                ? onRequestRemove(transaction.id)
                                : window.confirm("Remover este lançamento?") &&
                                  onRemove(transaction.id)
                            }
                          >
                            <Trash2 size={14} />
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                  return (
                    <Fragment key={transaction.id}>
                      {movement}
                      {hasNote && !inlineHistory && (
                        <tr
                          className="transaction-notice-row"
                          onFocus={() => {
                            if (position != null) setCurrentNotice(transaction.id);
                          }}
                        >
                          <td colSpan={7}>
                            <div className="transaction-notice-content">
                              <TransactionReviewNote
                                transaction={transaction}
                                onShowReference={reference ? () =>
                                  onLocateTransaction(reference.id, {
                                    origin: "grid",
                                    scroll: true,
                                  }) : undefined}
                              />
                              {nextNotice}
                            </div>
                          </td>
                        </tr>
                      )}
                      {fullText?.id === transaction.id && (
                        <tr className="transaction-full-text" aria-hidden="true">
                          <td colSpan={7}>{fullText.value}</td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </Fragment>
            ))}
          </tbody>
        </table>
        {visible.length === 0 && (
          <div className="empty-table" role="status">
            {conversion.noActivity && conversion.transactions.length === 0 ? (
              <>
                <p>Extrato sem movimentação no período.</p>
                <p>
                  A conversão foi concluída. Você pode baixar o OFX sem
                  lançamentos.
                </p>
              </>
            ) : (
              "Nenhum lançamento neste filtro."
            )}
          </div>
        )}
      </div>
      <footer className="grid-legend">
        {markers.has("?") && <span><b>?</b> Conferir</span>}
        {markers.has("≠") && <span><b>≠</b> Divergência</span>}
        {markers.has("i") && <span><b>i</b> Informação</span>}
        {visible.some((row) => !row.isDeleted && transactionHasState(row, "EDITED")) && (
          <span><i className="legend-edited" /> Campo alterado</span>
        )}
        <span>
          {search
            ? matchId
              ? "Primeira ocorrência"
              : "Nenhuma ocorrência neste filtro"
            : "Edite nas células"}
        </span>
      </footer>
      {adding && (
        <TransactionDialog
          initialDate={
            conversion.transactions[0]?.date ??
            new Date().toLocaleDateString("pt-BR")
          }
          onClose={() => setAdding(false)}
          onAdd={(draft) => {
            setFilter("ALL");
            onGroupChange(false);
            onAdd(draft);
            if (scroll.current) scroll.current.scrollTop = 0;
          }}
        />
      )}
    </section>
  );
}
