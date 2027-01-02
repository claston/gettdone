"""Explain extraction evidence without changing transactions or review decisions."""
import re
from math import isfinite

from app.application.conversion_quality import assess_conversion_quality
from app.application.parsers.pdf.sales_sections import VERIFIED_CASH_SECTION
from app.application.parsers.pdf.statement_review import BALANCE_DEPENDENCIES, INFERRED_AMOUNTS


def _get(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def review_metrics(analysis):
    """Carry the original inference through the existing review reason on reload."""
    metrics = _get(analysis, "pdf_processing_metrics")
    source = _get(analysis, "original_opening_inferred_from")
    if (source in {"posting", "closing"} and isinstance(metrics, dict)
            and metrics.get("export_recommendation_reason") in {"low_confidence_band", "medium_confidence_band"}):
        return {**metrics, "export_recommendation_reason": f"opening_inferred_from_{source}"}
    return metrics


def build_pdf_review_guidance(analysis):
    guidance = _pdf_guidance(analysis)
    count = _get(analysis, "unposted_count")
    if _get(analysis, "financial_document") is not None:
        return guidance
    # Stored job responses only carry the string-valued guidance map. Rebuild
    # the notice with current balance evidence, without parsing display text.
    if count is None:
        saved = _get(_get(analysis, "review_guidance"), "unposted_count")
        if isinstance(saved, str) and re.fullmatch(r"[1-9][0-9]{0,8}", saved):
            count = int(saved)
    metadata = {}
    notes = []
    if _get(review_metrics(analysis), "parser_selection_reason") == VERIFIED_CASH_SECTION:
        notes.append("Os valores da tabela de vendas ficaram fora da conversão. Confira os depósitos no extrato.")
    if _positive_int(count):
        metadata["unposted_count"] = str(count)
        notes.append("1 operação sem efetivação confirmada ficou fora dos totais e dos arquivos." if count == 1 else
                     f"{count} operações sem efetivação confirmada ficaram fora dos totais e dos arquivos.")
    scheduled = _get(review_metrics(analysis), "scheduled_entries_excluded")
    # Verified statements already carry the scheduled_transactions_excluded
    # warning rendered in both products. The typed grid has only a metric.
    if _positive_int(scheduled) and _get(analysis, "layout_inference_name") == "bradesco_empresas_negocios_extrato_lancamentos_v1":
        notes.append("1 lançamento futuro ou pendente ficou fora dos totais e dos arquivos." if scheduled == 1 else
                     f"{scheduled} lançamentos futuros ou pendentes ficaram fora dos totais e dos arquivos.")
    if not notes:
        return guidance
    note = " ".join(notes)
    if guidance:
        return {**guidance, **metadata, "message": guidance["message"] + " " + note}
    return {**metadata, "category": "information", "title": "Confira as operações efetivadas",
            "message": note + " Compare as operações com o documento antes de importar o OFX."}


def _pdf_guidance(analysis):
    if _get(analysis, "file_type") != "pdf" or _get(analysis, "financial_document") is not None:
        return None
    missing_agency = (_get(analysis, "layout_inference_name") in {
                          "sicoob_modern_printed_cash_columns_v1", "sicoob_extrato_conta_corrente_moderno_v1",
                          "sicredi_native_signed_value_balance_v1",
                      }
                      and not _get(analysis, "bank_branch") and not _get(analysis, "convert_bank_branch"))
    guidance = _extraction_guidance(analysis, missing_agency)
    scheduled = _get(review_metrics(analysis), "scheduled_entries_excluded")
    if _positive_int(scheduled) and _get(analysis, "layout_inference_name") in {
        "generic_statement_ptbr", "cresol_signed_cash_columns_v1", "maree_signed_cash_columns_v1",
    }:
        note = ("1 lançamento futuro ou pendente ficou fora dos totais e dos arquivos." if scheduled == 1 else
                f"{scheduled} lançamentos futuros ou pendentes ficaram fora dos totais e dos arquivos.")
        if guidance and guidance["category"] == "financial_discrepancy":
            return {**guidance, "message": guidance["message"] + " " + note}
        metrics = review_metrics(analysis)
        if guidance and any(_get(metrics, k) for k in (
                "partial_statement", "document_period_unavailable", "ocr_unresolved_rows", "opening_balance_ambiguous")):
            return {**guidance, "message": note + " " + guidance["message"]}
        bounds = (" Os saldos do período não foram confirmados." if _get(metrics, "balance_bounds_unavailable") else "")
        return {"category": "validation_incomplete", "title": "Confira os lançamentos efetivados",
                "message": note + bounds + " Compare as datas e os valores com o extrato antes de importar o OFX."}
    if not missing_agency:
        return guidance
    if not guidance:
        return {"category": "validation_incomplete", "title": "Confira a agência",
                "message": "O número da cooperativa não confirma a agência. Confira a agência antes de importar o OFX."}
    note = " Confira também a agência antes de importar o OFX. O número da cooperativa não confirma a agência."
    return {**guidance, "message": guidance["message"] + note}


def _extraction_guidance(analysis, missing_agency):
    guidance = _statement_guidance(analysis, missing_agency)
    scheduled = _get(review_metrics(analysis), "scheduled_entries_excluded")
    if (_get(analysis, "layout_inference_name") not in {
            "sicredi_native_signed_value_balance_v1", "banco_do_brasil_autoatendimento_cd_ocr_v1"}
            or not _positive_int(scheduled)):
        return guidance
    omitted = ("Ficou de fora 1 lançamento futuro." if scheduled == 1 else
               f"Ficaram de fora {scheduled} lançamentos futuros.")
    if guidance:
        return {**guidance, "message": omitted + " " + guidance["message"]}
    return {"category": "validation_incomplete", "title": "Confira os lançamentos efetivados",
            "message": omitted + " Confira os lançamentos no extrato antes de importar o OFX."}


def _statement_guidance(analysis, missing_agency):
    metrics = review_metrics(analysis) or {}

    def metric(key, default=0):
        return _get(metrics, key, default) or default

    codes = metric('canonical_warning_types_list', [])
    warnings = set(re.split(r'[,|]', codes) if isinstance(codes, str) else codes)
    warnings.update(filter(None, re.split(r'[,|]', metric('canonical_warning_types', ''))))
    warnings.discard('')
    rows = [*(_get(analysis, "report_transactions") or []), *(_get(analysis, "preview_transactions") or [])]
    grid = next((part for part in _get(analysis, "document_parts") or [] if _get(part, "grid_controls")), None)
    if grid:
        # Canonical warning codes describe extraction. The current rows and
        # interval counter describe the active projection after an edit.
        warnings.discard("balance_consistency_failed")
    for row in rows:
        if not _get(row, "is_deleted", False):
            warnings.update(_get(row, "warning_types", []) or [])
    reason = metric("export_recommendation_reason", "")
    dependent = warnings & BALANCE_DEPENDENCIES
    original_source = _get(analysis, "original_opening_inferred_from")
    inferred_opening = next((code for code in (f"opening_inferred_from_{original_source}", reason, metric("balance_validation_status", ""))
                             if code in {"opening_inferred_from_posting", "opening_inferred_from_closing"}), None)
    comparison = _get(analysis, "statement_balance_check")
    located = _located_details(analysis, rows)
    mismatch = bool(
        metric("balance_consistency_failed")
        or _get(comparison, "difference", 0)
        or any(_balance_description(_get(row, 'balance_check')) for row in rows if not _get(row, 'is_deleted', False))
        or warnings
        & {
            "balance_consistency_failed",
            "financial_validation_failed",
            "printed_summary_balance_mismatch",
            "printed_totals_differ_from_extracted_movements",
        }
    )
    if grid and not dependent and not metric("partial_statement") and not metric("ocr_unresolved_rows"):
        if mismatch:
            return {"category": "financial_discrepancy", "title": "Confira os saldos do extrato",
                    "message": "A variação entre os saldos difere da soma dos lançamentos. "
                               "Compare as datas e os valores com o PDF antes de importar o OFX." + _suffix(located)}
        if reason == "unconfirmed_balance_scope" and not inferred_opening:
            message = "Não foi possível confirmar os saldos de todo o período."
            if "closing_origin" not in grid and _get(analysis, "original_closing_reference"):
                message = "A última posição da conta não confirma o saldo no fim do período."
            elif _get(grid, "closing_origin") is None:
                message = "Não foi possível identificar um saldo final válido para a conta e o período."
            return {"category": "validation_incomplete", "title": "Confira o período do extrato",
                    "message": message + " Confira a conta, as datas e os saldos no PDF antes de importar o OFX."}
    if (not mismatch and not metric("partial_statement") and metric("statement_no_activity")
            and _get(analysis, "layout_inference_name") == "c6_explicit_no_activity_v1"):
        return {"category": "information", "title": "Extrato sem movimentação",
                "message": "O extrato informa que não houve lançamentos no mês. O saldo da consulta não confirma "
                           "o saldo final do período. Confira a conta e o mês no PDF."}
    if _get(analysis, "layout_inference_name") == "native_posting_columns_v1":
        conflict = "A variação entre os saldos não confere com os lançamentos. " if mismatch else ""
        coverage = ("Não foi possível confirmar o período completo. " if metric("document_period_unavailable")
                    or metric("partial_statement") else "")
        detail = ("Há texto sobre o valor no PDF. Confira os valores e os históricos marcados antes de importar o OFX. "
                  if "native_amount_overlap" in warnings else "Confira os valores no extrato antes de importar o OFX. ")
        return {
            "category": "financial_discrepancy" if mismatch else "validation_incomplete",
            "title": "Confira os lançamentos no extrato",
            "message": conflict + coverage + detail + "Os saldos inicial e final do período não foram confirmados.",
        }
    if (not mismatch and not metric("partial_statement") and reason == "incomplete_printed_positions"):
        message = ("O extrato não informa o saldo final." if _get(analysis, "closing_balance") is None else
                   "O extrato não informa todos os saldos.")
        return {"category": "validation_incomplete", "title": "Confira os lançamentos",
                "message": message + " Compare as entradas e saídas com o resumo do PDF antes de importar o OFX."}
    if _get(analysis, "layout_inference_name") == "caixa_timestamped_positions_ocr_v1":
        difference = metric("printed_interval_discrepancies")
        original = _get(analysis, "preview_transactions") or []
        marked = [i for i, row in enumerate(original, 1)
                  if "position_interval_mismatch" in (_get(row, "warning_types") or [])]
        conflict = "A variação entre os saldos não confere com os lançamentos. " if mismatch or difference else ""
        if (difference == 1 and len(marked) == 2 and marked[0] + 1 == marked[1]
                and len(original) == metric("statement_rows_parsed") and not any(_get(r, "is_deleted") for r in original)):
            conflict = (f"Na leitura original, os saldos entre os lançamentos {marked[0]} e {marked[1]} "
                        "da prévia não conferem com a movimentação. ")
        return {
            "category": "financial_discrepancy" if mismatch or difference else "validation_incomplete",
            "title": "Confira os saldos do extrato" if mismatch or difference else "Confira as posições da conta",
            "message": conflict + "Mantivemos a ordem do PDF. Confira as datas, os valores e os saldos marcados "
                       "no extrato. Não foi possível confirmar o saldo final."
                       + (" Confira também os saldos diários junto às datas marcadas."
                          if "daily_position_date_unconfirmed" in warnings else ""),
        }
    if _get(analysis, "layout_inference_name") == "itau_empresas_extrato_completo_tabela_v1":
        for part in _get(analysis, "document_parts") or []:
            if _get(part, "terminal_comparison") == "different":
                return {
                    "category": "financial_discrepancy",
                    "title": "Confira o saldo final",
                    "message": "O saldo final da conta difere do último total diário disponível. "
                    "Confira no PDF as datas e se cada saldo inclui aplicações automáticas antes de exportar. "
                    "Os saldos inicial e final da conta não foram confirmados.",
                }
    if (not mismatch and not dependent and not metric("partial_statement")
            and _get(analysis, "layout_inference_name") == "banco_do_brasil_extrato_conta_corrente_lancamentos_v1"
            and metric("financial_controls_validated") and (scheduled := metric("scheduled_entries_excluded"))):
        omitted = ("Ficou de fora 1 lançamento futuro." if scheduled == 1 else
                   f"Ficaram de fora {scheduled} lançamentos futuros.")
        return {
            "category": "validation_incomplete",
            "title": "Confira os lançamentos efetivados",
            "message": omitted + " Usamos o saldo da conta, sem somar as aplicações. "
                       "Compare os débitos do período com os do extrato antes de importar o OFX.",
        }
    if not mismatch and _get(analysis, "layout_inference_name") == "outlined_daily_cash_grid_v1":
        return {
            "category": "validation_incomplete",
            "title": "Confira os limites do trecho",
            "message": "O desenho das letras e dos números permitiu ler o trecho. Os saldos diários não confirmam "
                       "todas as operações das extremidades. Confira os lançamentos marcados e os dados da conta "
                       "antes de importar o OFX. A cobertura do período não foi confirmada.",
        }
    if not mismatch and "posting_outside_period" in warnings and metric("partial_statement"):
        return {
            "category": "validation_incomplete",
            "title": "Confira as datas do extrato",
            "message": "Há lançamentos fora do período indicado no PDF. Mantivemos as datas impressas. "
                       "Confira os lançamentos marcados antes de exportar. A cobertura e os saldos do período não foram confirmados.",
        }
    if not mismatch and not metric("partial_statement") and warnings & {
            "ocr_direction_from_printed_shape", "ocr_position_from_printed_shape"}:
        return {
            "category": "validation_incomplete",
            "title": "Confira os valores marcados",
            "message": "Usamos o desenho dos caracteres no PDF para ler campos que ficaram incompletos. "
                       "Compare o sinal dos valores e os saldos marcados com o extrato antes de exportar."
                       + (" Os depósitos pendentes ficaram fora da movimentação." if "pending_deposits_excluded" in warnings else ""),
        }
    if not mismatch and any(_get(part, "reason") == "post_period_entries"
                            for part in _get(analysis, "document_parts") or []):
        return {
            "category": "validation_incomplete",
            "title": "Confira as tabelas do extrato",
            "message": "Incluímos os lançamentos do período identificados nas tabelas. "
                       "Confira as datas no PDF. Não foi possível confirmar a cobertura nem o saldo de todo o período.",
        }
    prefix = next((part for part in _get(analysis, "document_parts") or []
                   if _get(part, "reason") == "undated_prefix_excluded" and not _get(part, "included_in_statement")), None)
    if prefix and (count := len(_get(prefix, "occurrences") or [])):
        missing = ("Ficou de fora 1 lançamento sem data" if count == 1 else
                   f"Ficaram de fora {count} lançamentos sem data")
        return {
            "category": "financial_discrepancy" if mismatch else "validation_incomplete",
            "title": "Conversão parcial do extrato",
            "message": missing + " no início do trecho. Os totais incluem apenas a parte com datas confirmadas. "
                       + ("Os saldos ou totais também divergem. " if mismatch else "")
                       + "Confira as páginas anteriores e os dados da conta antes de importar o OFX.",
        }
    if "undated_grid_excluded" in warnings:
        return {
            "category": "financial_discrepancy" if mismatch else "validation_incomplete",
            "title": "Conversão parcial do extrato",
            "message": "Incluímos somente a primeira tabela. A outra tabela ficou de fora porque há lançamento sem data confirmada. "
            + ("Os saldos ou totais também divergem. " if mismatch else "")
            + "Confira as duas tabelas e possíveis repetições no PDF antes de usar os arquivos.",
        }
    if not mismatch and not dependent and not metric("partial_statement") and reason == "ocr_field_review":
        return {
            "category": "validation_incomplete",
            "title": "Confira os campos marcados",
            "message": "A leitura de alguns campos ficou incerta. Confira os valores, os centavos e os saldos marcados no PDF."
                       + (" Confira também o número do documento marcado." if "ocr_reference_confidence_unconfirmed" in warnings else ""),
        }
    if (not mismatch and not dependent and not metric("partial_statement") and warnings &
            {"ocr_description_confidence_unconfirmed", "ocr_reference_confidence_unconfirmed"}):
        return {
            "category": "validation_incomplete",
            "title": "Confira os textos marcados",
            "message": "A leitura de alguns históricos ou números de documento ficou incerta. "
                       "Compare os campos marcados com o extrato antes de exportar."
                       + (" Confira também a agência antes de importar o OFX. O extrato identifica a cooperativa."
                          if _get(analysis, "layout_inference_name") == "sicredi_visual_signed_cash_v1"
                          and not _get(analysis, "bank_branch") else ""),
        }
    origin_notice = ""
    if (_get(analysis, "layout_inference_name") == "native_statement_origin_column_v1"
            and not all(_get(analysis, key) for key in ("bank_code", "bank_branch", "account_number"))):
        origin_notice = (" A coluna Ag/Origem indica a origem de cada lançamento. "
                         "Confira o banco, a agência e a conta do extrato antes de importar o OFX.")
        if not mismatch and not metric("partial_statement") and not dependent:
            return {"category": "validation_incomplete", "title": "Confira a conta do extrato",
                    "message": "A identificação da conta está incompleta." + origin_notice}
    if mismatch:
        partial = metric("partial_statement") or "partial_statement" in warnings
        uncertain = [field for field, code in (
            ("o valor", "ocr_amount_confidence_unconfirmed"),
            ("o saldo", "ocr_control_confidence_unconfirmed"),
            ("o histórico", "ocr_description_confidence_unconfirmed"),
            ("o número do documento", "ocr_reference_confidence_unconfirmed"),
        ) if code in warnings]
        if uncertain:
            fields = " e ".join(filter(None, (", ".join(uncertain[:-1]), uncertain[-1])))
            origin_notice += f" Nos lançamentos marcados, compare também {fields} com o PDF."
        if (metric("printed_interval_discrepancies") and not dependent and not partial
                and not metric("ocr_unresolved_rows") and metric("statement_row_coverage_rate") == 1
                and metric("statement_rows_expected") == metric("statement_rows_parsed") > 0):
            missing = " Não identificamos o saldo inicial." if metric("balance_bounds_unavailable") else ""
            return {
                "category": "financial_discrepancy",
                "title": "Confira os saldos do extrato",
                "message": "Na leitura original, preservamos os valores impressos. A variação entre saldos do PDF "
                "difere da soma dos lançamentos impressos no intervalo." + missing
                + " Compare os lançamentos e os saldos no PDF antes de baixar." + _suffix(located) + origin_notice,
            }
        return {
            "category": "financial_discrepancy",
            "title": "Divergência financeira encontrada",
            "message": "Os lançamentos e os saldos ou totais de referência não conferem. Não foi possível confirmar a causa. "
            + ("A cobertura do período não foi confirmada. " if partial else "")
            + "Confira a comparação no PDF antes de alterar valores ou concluir a revisão." + _suffix(located) + origin_notice,
        }
    grouped = next((part for part in _get(analysis, "document_parts") or []
                    if _get(part, "calculated_closing_balance") is not None), None)
    if (grouped and not _get(grouped, "grid_controls") and not warnings
            and not metric("partial_statement") and not metric("document_period_unavailable")
            and not any(_get(p, "requires_review") and p is not grouped for p in _get(analysis, "document_parts"))):
        if reason == "opening_inferred_from_posting":
            message = "Calculamos o saldo inicial a partir do saldo de um lançamento e dos movimentos anteriores."
        elif reason == "opening_inferred_from_closing":
            message = "Calculamos o saldo inicial a partir do saldo final e dos lançamentos do período."
        elif _get(grouped, "closing_origin") != "printed":
            message = "Calculamos os saldos a partir do saldo inicial. O saldo final da conta não foi confirmado."
        elif not _get(grouped, "printed_position_sequences"):
            message = "Os saldos inicial e final constam no PDF. Os saldos de cada lançamento foram calculados."
        else:
            message = "Usamos os saldos do PDF e calculamos as posições que faltavam."
        return {"category": "validation_incomplete", "title": "Confira os saldos",
                "message": message + " Confira no PDF se todos os lançamentos do período foram incluídos."}
    shared = "shared_operation_reference" in warnings
    contextual = any(
        metric(key)
        for key in (
            "partial_statement",
            "document_period_unavailable",
            "opening_balance_ambiguous",
            "balance_bounds_unavailable",
            "ocr_unresolved_rows",
            "ocr_review_fields_count",
            "ocr_review_rows_count",
            "ocr_annotations_detected",
            "statement_validation_failed",
        )
    ) or (metric('statement_rows_expected') > 0 and
          (metric('statement_rows_parsed') < metric('statement_rows_expected') or metric('statement_row_coverage_rate', 1) < 1))
    contextual = contextual or inferred_opening or metric('balance_validation_status', '') == 'review_required' or any(
        _get(part, 'requires_review', False) for part in (_get(analysis, 'document_parts') or []))
    if (not shared and not warnings and not contextual and not located
            and metric("export_recommendation", "") != "review_recommended"):
        return None
    if (reason == 'medium_confidence_band' and metric('confidence_band', '') == 'medium'
            and not warnings and not contextual and not located
            and metric('balance_validation_status', '') not in {'opening_inferred_from_closing', 'not_available'}):
        quality = assess_conversion_quality(status='success', conversion_type='pdf',
            transactions_count=_get(analysis, 'transactions_total'),
            layout_name=_get(analysis, 'layout_inference_name'),
            layout_confidence=_get(analysis, 'layout_inference_confidence'),
            selected_parser=metric('selected_parser', ''),
            warning_count=max(metric('canonical_warning_count'), metric('canonical_warning_transactions_count')),
            balance_failed=metric('balance_consistency_failed'))
        if quality.status == 'clean':
            if missing_agency:
                return None
            return {'category': 'information', 'title': 'Conversão concluída',
                    'message': 'Os lançamentos foram extraídos sem alertas de revisão.'}
    controls = (
        metric("financial_controls_validated") == 1
        and metric("balance_validation_status", "") == "validated"
        and metric("printed_balance_checks") > 0
        and metric("statement_row_coverage_rate") == 1
    )
    only_reference = warnings <= {"shared_operation_reference", "manual_review_recommended"}
    known_reason = reason in {
        "",
        "low_confidence_band",
        "medium_confidence_band",
        "high_confidence_band",
        "complete_movement_section_and_printed_controls_validated",
    }
    if shared and controls and only_reference and not contextual and known_reason:
        return {
            "category": "information",
            "title": "Referências de operação compartilhadas",
            "message": "Na leitura original, os controles financeiros impressos e a cobertura dos movimentos conferiram. "
            "Há lançamentos com a mesma referência de operação; isso não comprova duplicidade. "
            "Eles foram preservados como aparecem no PDF. Não exclua movimentos apenas pela referência.",
        }
    details = []
    if metric('partial_statement') or 'partial_statement' in warnings:
        details.append('A cobertura do documento está incompleta ou não foi confirmada. Confira as páginas e os períodos incluídos.')
    if metric('document_period_unavailable') or 'document_period_unavailable' in warnings:
        details.append('O período completo não foi confirmado no documento; confira as datas inicial e final.')
    if 'statement_blocks_not_contiguous' in warnings:
        details.append('Os blocos têm lacunas, períodos sobrepostos ou saldos sem continuidade confirmada.')
    if inferred_opening == "opening_inferred_from_closing":
        details.append("O saldo inicial foi inferido a partir do fechamento. Confira os lançamentos do período no PDF.")
    elif inferred_opening:
        details.append("O saldo inicial foi inferido a partir de um saldo posterior. Confira os lançamentos anteriores no PDF.")
    if dependent:
        if dependent & INFERRED_AMOUNTS:
            details.append("Na leitura original, usamos a diferença entre os saldos para estimar o valor ou o sinal "
                           "de um ou mais lançamentos. Confira os lançamentos indicados no PDF antes de exportar.")
        else:
            details.append("Na leitura original, estimamos um saldo a partir dos lançamentos. Confira o saldo no PDF.")
    if metric('opening_balance_ambiguous'):
        details.append('O saldo inicial tem mais de uma interpretação possível e precisa ser conferido.')
    if metric('balance_bounds_unavailable') or reason == 'no_printed_balance_controls':
        details.append('Os saldos ou controles impressos necessários para conferir o período não estão disponíveis.')
    if reason == "unverified_visual_recovery":
        details.append("A leitura por OCR foi concluída, mas sua validação financeira está incompleta.")
    # Counts describe their original, limited scope. Neither one proves a global balance.
    if not dependent and not inferred_opening and "financial_validation_failed" not in warnings:
        if metric("balance_consistency_checked"):
            count = metric("balance_consistency_checked")
            details.append("Na leitura original, uma verificação entre saldos conferiu." if count == 1 else
                           f"Na leitura original, {count} verificações entre saldos conferiram.")
        elif metric("printed_balance_checks"):
            count = metric("printed_balance_checks")
            details.append("Na leitura original, foi conferido um controle impresso." if count == 1 else
                           f"Na leitura original, foram conferidos {count} controles impressos.")
    if dependent or inferred_opening:
        details.append("Os mesmos saldos usados no cálculo não confirmam o resultado de forma independente.")
    elif (metric("balance_consistency_checked") or metric("printed_balance_checks")) and "financial_validation_failed" not in warnings:
        details.append("Essas verificações não certificam o saldo global nem a cobertura completa do período. Confira os limites no PDF.")
    else:
        details.append(
            "A validação automática não dispõe de controles suficientes para confirmar todos os dados. "
            "Confira os lançamentos e a cobertura do período no PDF; "
            "confiança técnica reduzida, por si só, não indica erro financeiro."
        )
    if shared:
        details.append("Uma referência de operação compartilhada não comprova duplicidade; os movimentos foram preservados.")
    details.extend(located)
    return {"category": "validation_incomplete", "title": "Validação automática incompleta", "message": " ".join(details)}


def _suffix(details):
    return ' ' + ' '.join(details) if details else ''


def _positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _balance_description(check):
    values = [_get(check, key) for key in ('expected_balance', 'reported_balance', 'difference')]
    if not all(isinstance(n, (float, int)) and not isinstance(n, bool) and isfinite(n) for n in values) or not values[-1]:
        return None
    formatted = [f'{value:,.2f}'.replace(',', '|').replace('.', ',').replace('|', '.') for value in values]
    return f'saldo calculado {formatted[0]}, saldo informado {formatted[1]}, diferença {formatted[2]}.'


def _located_details(analysis, rows):
    details = []
    comparison = _balance_description(_get(analysis, 'statement_balance_check'))
    if comparison:
        details.append('Comparação do período: ' + comparison)
    fields = {'ocr_amount_confidence_unconfirmed': 'O valor precisa ser conferido no PDF.',
              'ocr_date_confidence_unconfirmed': 'A data precisa ser conferida no PDF.',
              'ocr_control_confidence_unconfirmed': 'O controle financeiro precisa ser conferido no PDF.'}
    for row in rows:
        if _get(row, 'is_deleted', False):
            continue
        page, line = _get(row, 'source_page'), _get(row, 'source_line')
        if not _positive_int(page):
            continue
        location = f'Página {page}' + (f', linha {line}' if _positive_int(line) else '') + ': '
        balance = _balance_description(_get(row, 'balance_check'))
        if balance:
            details.append(location + balance)
        for code in _get(row, 'warning_types', []) or []:
            if code in fields:
                details.append(location + fields[code])
    for index, part in enumerate(_get(analysis, 'document_parts', []) or [], 1):
        terminal = _get(part, "closing_interval_check")
        detail = _balance_description(terminal)
        if detail and detail != comparison:
            line = _get(terminal, "reference_line")
            page = _get(terminal, "reference_page")
            anchor = f" da página {page}, linha {line}" if _positive_int(page) and _positive_int(line) else ""
            details.append(f"Da posição{anchor} até o fechamento, " + detail)
        if not _get(part, 'requires_review', False) or (comparison and _get(part, 'balance_controls')):
            continue
        pages = [str(page) for page in (_get(part, 'pages', []) or []) if _positive_int(page)]
        if pages:
            label = f'Bloco {index}' if _get(part, 'included_in_statement', False) else 'Trecho separado'
            details.append(f'{label}, páginas {", ".join(pages)}: confira a cobertura e os controles desse trecho no PDF.')
    unique = list(dict.fromkeys(details))
    overflow = [f'Há mais {len(unique)-6} ocorrências; consulte os detalhes dos lançamentos e blocos.'] if len(unique) > 6 else []
    return unique[:6] + overflow
