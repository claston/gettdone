"""Route recognized native statement grids using their original glyph evidence."""
import re
from dataclasses import replace

from app.application.normalization.text import normalize_upper_text as upper
from app.application.parsers.pdf.document_period import require_period_context, unique_document_period
from app.application.parsers.pdf.native_table_source import read_native_table_source
from app.application.parsers.pdf.sicoob_cash_controls import is_sisbr_history_grid
from app.application.parsers.pdf.verified_statements import DATE, day, fail


def _kind(text):
    from app.application.parsers.pdf.positional_monthly_statements import positional_kind

    positional = positional_kind(text)
    if positional:
        return positional
    compact = re.sub(r"[\s-]+", "", upper(text))
    if all(marker in compact for marker in ("EXTRATODECONTACORRENTE", "SALDOCONTA/RENDE+",
                                            "RENDIMENTOPREVISTORENDE+", "ENTRADASESAIDAS")):
        return "banestes_rende"
    if all(marker in compact for marker in ("APLICATIVOSANTANDEREMPRESAS",
            "VOCEALCANCOUONUMEROMAXIMODECONSULTAS", "PARAVERTODOSOSLANCAMENTOS")):
        return "santander_limited"
    if all(marker in compact for marker in ("290PAGSEGUROINTERNETS/A", "EXTRATODACONTA", "DESCRICAO", "SALDODODIA")):
        return "pagbank_daily"
    if is_sisbr_history_grid(text):
        return "sicoob_split_cd"
    from app.application.parsers.pdf.descending_web_cards import is_period_web_cards

    if is_period_web_cards(text):
        return "descending_cards"
    if all(marker in compact for marker in ("NDDIP", "CONTADIGITAL", "TOTALCREDITO", "TOTALDEBITO", "QUANTIDADEDEOPERACOES")):
        return "ndd"
    if all(marker in compact for marker in ("BTG", "CONTACORRENTEPJ", "ENTRADAS/SAIDAS(R$)", "SALDODEABERTURA")):
        return "btg"
    if all(marker in compact for marker in ("UNIPRIME", "COOPERATIVA", "EXTRATODE", "SALDOANTERIOR", "HISTORICO", "VALOR(R$)")):
        return "uniprime"
    if all(marker in compact for marker in ("CLIENTECONTAATUAL", "BALANCETE", "MOVIMENTO", "AG.ORIGEM", "VALORR$", "SALDO")):
        return "bb"
    if all(marker in compact for marker in ("INFINITEPAY", "HORA", "VALOR(R$)", "TOTALDEENTRADAS", "TOTALDESAIDAS")):
        return "infinitepay"
    from app.application.sweep_statement_detection import INFINITEPAY, MERCADO_PAGO, identify_sweep_statement

    sweep = identify_sweep_statement(text)
    if sweep == MERCADO_PAGO and all(re.search(rf"{label}:\s*R\$\s*0,00\b", upper(text)) for label in ("ENTRADAS", "SAIDAS")):
        return "mercado_inactive"
    if sweep == MERCADO_PAGO:
        return "mercado_grid"
    if sweep == INFINITEPAY and "HORA" in compact:
        return "infinitepay"
    # Account-owner labels vary (Nome/Titular) and do not define this financial grid.
    if all(marker in compact for marker in ("EXTRATODECONTA", "DETALHEDOSMOVIMENTOS", "SALDOINICIAL",
                                            "SALDOFINAL", "ENTRADAS", "SAIDAS")):
        return "account_detail"
    if all(marker in compact for marker in ("REVOLUT", "EXTRATOEMBRL", "RESUMODOSALDO", "VALORESDESCONTADOS", "VALORESRECEBIDOS")):
        return "revolut"
    if (all(marker in compact for marker in ("EXTRATODECONTACORRENTE", "LANCAMENTOS", "DIA", "HISTORICO", "VALOR",
                                            "SALDOANTERIOR", "SALDODIA")) and "LOTE" not in compact):
        return "three_column_cd"
    return None


def parse_followup_native_tables(raw, page_texts):
    from app.application.parsers.pdf.origin_column_statement import is_origin_column_statement, parse_origin_column_statement
    from app.application.parsers.pdf.protocol_daily_cash import is_protocol_daily_cash, parse_protocol_daily_cash

    if is_origin_column_statement("\n".join(page_texts)):
        source = read_native_table_source(raw, preserve_text_objects=True)
        return parse_origin_column_statement(source), source
    if is_protocol_daily_cash("\n".join(page_texts)):
        source = read_native_table_source(raw)
        return parse_protocol_daily_cash(source), source
    compact = upper("\n".join(page_texts)).replace(" ", "")
    inactive_matrix = all(marker in compact for marker in ("SICREDI", "PERIODO:DE", "DEBITO", "CREDITO", "SALDOATUAL"))
    if "ACONTANAOFOIMOVIMENTADA" in compact or inactive_matrix:
        from app.application.parsers.pdf.inactive_cash_tables import parse_inactive_cash_table

        source = read_native_table_source(raw)
        inactive = parse_inactive_cash_table(raw, source)
        if inactive is not None:
            return inactive, source
    from app.application.parsers.pdf.period_signed_tables import C6, identify_period_signed_table, parse_period_signed_table

    if identify_period_signed_table("\n".join(page_texts)) == C6:
        source = read_native_table_source(raw)
        pages = ["\n".join(line.text for line in page.lines) for page in source.pages]
        return parse_period_signed_table(pages, C6, source), source
    from app.application.parsers.pdf.daily_balance_groups import is_daily_balance_groups, parse_daily_balance_groups

    if is_daily_balance_groups("\n".join(page_texts)):
        source = read_native_table_source(raw)
        return parse_daily_balance_groups(source), source
    from app.application.parsers.pdf.grouped_daily_cash import is_grouped_daily_cash, parse_grouped_daily_cash

    if is_grouped_daily_cash("\n".join(page_texts)):
        source = read_native_table_source(raw)
        return parse_grouped_daily_cash(source), source
    from app.application.parsers.pdf.consolidated_cash_columns import consolidated_cash_kind, parse_consolidated_cash

    consolidated = consolidated_cash_kind("\n".join(page_texts))
    if consolidated:
        source = read_native_table_source(raw)
        return parse_consolidated_cash(source, consolidated), source

    from app.application.parsers.pdf.reviewed_native_statements import parse_reviewed_native

    reviewed = parse_reviewed_native(raw, page_texts)
    if reviewed is not None:
        return reviewed
    from app.application.parsers.pdf.reviewed_cash_columns import parse_reviewed_cash, reviewed_cash_kind, supports_reviewed_cash_columns

    cash_kind = reviewed_cash_kind("\n".join(page_texts))
    if cash_kind:
        source = read_native_table_source(raw)
        if supports_reviewed_cash_columns(source,cash_kind):
            return parse_reviewed_cash(source, cash_kind), source
    kind = _kind("\n".join(page_texts))
    if kind is None:
        return None
    source = read_native_table_source(raw)
    if kind in {"lot_origin", "banrisul_month"}:
        from app.application.parsers.pdf.positional_monthly_statements import parse_banrisul_month, parse_lot_origin

        statement = parse_lot_origin(source) if kind == "lot_origin" else parse_banrisul_month(source)
        return statement, source
    if kind == "banestes_rende":
        from app.application.parsers.pdf.banestes_rende import parse_banestes_rende

        return parse_banestes_rende(source), source
    if kind == "santander_limited":
        from app.application.parsers.pdf.santander_app_limited import parse_santander_app_limited

        statement = parse_santander_app_limited(source)
        return (statement, source) if statement is not None else None
    if kind == "pagbank_daily":
        from app.application.parsers.pdf.pagbank_native_daily import parse_pagbank_native_daily

        return parse_pagbank_native_daily(source), source
    if kind == "sicoob_split_cd":
        from app.application.parsers.pdf.sicoob_native_split_cd import parse_sicoob_native_split_cd

        statement = parse_sicoob_native_split_cd(source)
        return (statement, source) if statement is not None else None
    if kind == "descending_cards":
        from app.application.parsers.pdf.descending_web_cards import parse_descending_web_cards

        return parse_descending_web_cards(source), source
    if kind == "mercado_grid":
        from app.application.parsers.pdf.mercado_pago_native_grid import parse_mercado_pago_native_grid

        statement = parse_mercado_pago_native_grid(raw, source)
        return (statement, source) if statement is not None else None
    if kind == "mercado_inactive":
        from app.application.parsers.pdf.mercado_pago_inactive import parse_mercado_pago_inactive

        statement = parse_mercado_pago_inactive(raw, source)
        # Active or unproven documents retain the existing strict ledger path.
        return (statement, source) if statement is not None else None
    if kind == "three_column_cd":
        from statistics import median

        from app.application.parsers.pdf.three_column_cd_native import parse_three_column_cd

        dates = [line for page in source.pages for line in page.lines if re.fullmatch(DATE, line.text)]
        headers = {upper(line.text): line.bbox for line in source.pages[0].lines}
        if dates and "HISTORICO" in headers and "VALOR" in headers:
            source = read_native_table_source(raw, decorative_history=(headers["HISTORICO"]["left"] - .01,
                headers["VALOR"]["left"] - .03, median(line.bbox["height"] for line in dates) * 2))
        statement = parse_three_column_cd(source)
    elif kind == "ndd":
        from app.application.parsers.pdf.ndd_native import parse_ndd_native

        statement = parse_ndd_native(source)
    elif kind == "btg":
        from app.application.parsers.pdf.btg_pj_ocr import parse_btg_pj

        # Canonicalize header spelling only; every box and word stays attached
        # to the source glyphs. Content and financial tokens are not rewritten.
        aliases = {re.sub(r"\s+", "", value): value for value in (
            "ENTRADAS / SAIDAS (R$)", "SALDO (R$)", "DATA LANCAMENTO", "DESCRICAO DO LANCAMENTO")}
        pages = [replace(page, lines=[replace(line, text=aliases.get(re.sub(r"\s+", "", upper(line.text)), line.text))
                                       for line in page.lines]) for page in source.pages]
        source = replace(source, pages=pages)
        statement = parse_btg_pj(source, native=True)
    elif kind == "bb":
        from app.application.parsers.pdf.bb_cash_ocr import parse_bb_cash_ocr

        statement = parse_bb_cash_ocr(source)
    elif kind == "uniprime":
        statement, source = _uniprime(source)
    elif kind == "revolut":
        from app.application.parsers.pdf.revolut_native import parse_revolut_native

        statement = parse_revolut_native(source)
    elif kind == "account_detail":
        from app.application.parsers.pdf.native_account_detail import parse_account_detail

        statement = parse_account_detail(source)
    else:
        from app.application.parsers.pdf.infinitepay_native import parse_infinitepay_native

        statement = parse_infinitepay_native(source)
    if statement is None:
        fail("Não foi possível reconhecer as colunas do extrato nativo.")
    return statement, source


def _uniprime(source):
    from app.application.parsers.pdf.uniprime_ocr import parse_uniprime

    text = upper("\n".join(line.text for page in source.pages for line in page.lines))
    periods = set(re.findall(rf"EXTRATO DE\s+({DATE})\s+A\s+({DATE})", text))
    start, end = unique_document_period(periods)
    recovered, pages = set(), []
    for page in source.pages:
        words = {word.id: word for word in page.words}
        history_headers = [line for line in page.lines if upper(line.text) == "HISTORICO"]
        history_header = history_headers[0] if len(history_headers) == 1 else None
        lines = []
        for line in page.lines:
            date_prefix = re.match(r"^(\d{2}/\d{2}/(?:\d{1,3}(?:\.{3}|…)|\d{4}))\s+.+", line.text)
            cells = [words[key] for key in line.word_ids]
            if date_prefix and len(cells) > 1 and cells[0].text == date_prefix[1]:
                rest = cells[1:]
                left = min(word.bbox["left"] for word in rest)
                right = max(word.bbox["left"] + word.bbox["width"] for word in rest)
                lines.append(replace(line, id=line.id + ":ref", text=" ".join(word.text for word in rest),
                    bbox={**line.bbox, "left": left, "width": right - left}, word_ids=tuple(word.id for word in rest)))
                line = replace(line, id=line.id + ":date", text=cells[0].text, bbox=cells[0].bbox, word_ids=(cells[0].id,))
            normalized = re.sub(r"\s+", "", upper(line.text))
            if normalized.startswith("VALOR(R$)SALDO("):
                cells = [words[key] for key in line.word_ids]
                split = next((index for index, word in enumerate(cells) if upper(word.text).startswith("SALDO")), None)
                if split is None:
                    fail()
                for label, group in (("VALOR (R$)", cells[:split]), ("SALDO (R$)", cells[split:])):
                    left = min(word.bbox["left"] for word in group)
                    right = max(word.bbox["left"] + word.bbox["width"] for word in group)
                    lines.append(replace(line, id=line.id + label, text=label,
                        bbox={**line.bbox, "left": left, "width": right - left}, word_ids=tuple(word.id for word in group)))
                continue
            if normalized.startswith("SALDO("):
                line = replace(line, text="SALDO (R$)")
            clipped = re.fullmatch(r"(\d{2}/\d{2})/(\d{1,3})(?:\.{3}|…)", line.text)
            if clipped:
                eligible = []
                require_period_context(start, end)
                for year in range(int(start[:4]), int(end[:4]) + 1):
                    if not str(year).startswith(clipped[2]):
                        continue
                    value = f"{clipped[1]}/{year}"
                    if start <= day(value) <= end:
                        eligible.append(value)
                if len(eligible) != 1:
                    fail("O ano truncado Uniprime não pode ser confirmado pelo período.")
                recovered.add((page.page_number, line.line_index))
                line = replace(line, text=eligible[0])
            if (history_header and line.bbox["top"] > history_header.bbox["top"]
                    and line.bbox["left"] < history_header.bbox["left"] - .015
                    < line.bbox["left"] + line.bbox["width"]):
                cells = [words[key] for key in line.word_ids]
                groups = ([word for word in cells if word.bbox["left"] < history_header.bbox["left"] - .015],
                          [word for word in cells if word.bbox["left"] >= history_header.bbox["left"] - .015])
                if all(groups):
                    for role, group in zip(("reference", "history"), groups, strict=True):
                        left = min(word.bbox["left"] for word in group)
                        right = max(word.bbox["left"] + word.bbox["width"] for word in group)
                        lines.append(replace(line, id=line.id + role, text=" ".join(word.text for word in group),
                            bbox={**line.bbox, "left": left, "width": right - left}, word_ids=tuple(word.id for word in group)))
                    continue
            lines.append(line)
        pages.append(replace(page, lines=lines))
    source = replace(source, pages=pages)
    statement = parse_uniprime(source)
    if statement is None:
        fail()
    statement.rows = [replace(row, warnings=[*row.warnings, "manual_review_recommended", "date_year_from_statement_period"])
                      if recovered.intersection(row.source_line_refs) else row for row in statement.rows]
    return statement, source
