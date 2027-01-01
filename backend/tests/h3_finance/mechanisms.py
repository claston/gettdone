"""Small routing index. Facts, properties and enforcement tiers belong to CASES."""

from dataclasses import dataclass

from .monetary import KINDS
from .ownership import CASES as OWNERSHIP
from .postings import KINDS as POSTINGS
from .sicoob import HOLDS


@dataclass(frozen=True)
class Route:
    risk: str
    property: str
    cases: tuple[str, ...]
    test: str = ""  # Additional pytest node outside the H3 oracle, when needed.


MECHANISMS = {
    "relogio": Route("Ano da execução substitui a competência", "PF35", tuple(f"clock-pdf-{i}" for i in range(1, 5))),
    "limites-ocr": Route("Ausência ou conflito de evidência no Sicoob", "PF12",
                         tuple(f"{kind}-ocr-0" for kind in HOLDS)),
    "referencia-ocr": Route("Fragmentos adjacentes com testemunha independente", "PF19", ("fragment-ocr-1",),
                            "backend/tests/test_causal_documents.py::test_fragment_keeps_the_two_printed_words"),
    "agenda-terminal": Route("Agenda interfere no período do caixa", "PF06", ("agenda-ocr-1",),
                             "backend/tests/test_causal_documents.py::test_agenda_contrast_removes_only_the_terminal_page"),
    "ordem-periodo": Route("Ordem de LINE perde o intervalo impresso", "PF20",
                           ("period_order-ocr-0", "period_order-ocr-1"),
                           "backend/tests/test_causal_documents.py::test_only_period_line_order_changes"),
    "periodo-citado": Route("Período no histórico substitui o ano do caixa", "PF20",
                            ("quoted_full-ocr-0", "quoted_period-ocr-0", "quoted_period-ocr-1"),
                            "backend/tests/test_causal_documents.py::test_only_period_line_order_changes"),
    "dia-vinculado": Route("Deslocamento do dia com vínculos de palavras", "PF29", ("linked_day-ocr-1",)),
    "valor-posicao": Route("Valor abreviado confundido com saldo ou aviso deslocado", "PF34",
                           tuple(f"{kind}-pdf-{i}" for kind in ("precision", "displaced") for i in (1, 2)),
                           "backend/tests/test_variable_positions.py::test_every_position_and_signed_movement_survives_in_printed_order"),
    "data-narrativa": Route("Referência tratada como data do grupo", "PF30", ("narrative-pdf-0", "narrative-pdf-1")),
    "rodape": Route("Perda de operações após contato", "PF31", ("footer-pdf-0", "footer-pdf-1")),
    "controle-citado": Route("Histórico tratado como saldo", "PF32", ("memo-pdf-0", "memo-pdf-1")),
    "ordem-contabil": Route("Posição física publicada como extremo", "PF33",
                            tuple(f"{kind}-pdf-0" for kind in POSTINGS),
                            "backend/tests/test_balance_authority.py::test_materialization_preserves_only_authorized_bounds"),
    "datas-ocr": Route("Dia impresso perdido antes da herança", "PF29",
                       (*(f"day-ocr-{i}" for i in range(8)), "day_mismatch-ocr-1", "day_tie-ocr-0", "day_missing-ocr-0"),
                       "backend/tests/test_ocr_date_ownership.py::test_explicit_day_survives_balanced_offset"),
    "valor": Route("Perda de dígito, sinal ou direção da coluna", "PF28",
                   tuple(f"{kind}-{fmt}-{i}" for fmt in ("csv", "xlsx") for kind in KINDS
                         for i in range(6 if kind == "money" else 1)),
                   "backend/tests/test_structured_amounts.py::test_direction_is_not_a_license_to_overwrite_sign"),
    "rotas-periodo": Route("O título não pode mudar o escopo financeiro", "PF26",
                           tuple(f"route_{name}-pdf-{i}" for name in ("period", "crossing", "overlap") for i in range(1, 5)),
                           "backend/tests/test_statement_route_scope.py::test_independent_closing"),
    "periodos-mistos": Route("Perda de lançamentos ou inclusão indevida em seção complementar", "PF25",
                             (*(f"crossing-pdf-{i}" for i in range(4)), "gross_difference-pdf-0", "overlap-pdf-0"),
                             "backend/tests/test_mixed_statement_periods.py::test_period_downloads"),
    "geometria": Route("Ordem dos blocos OCR altera o papel ou o dono da quantia", "PF16",
                       (*(f"columns-ocr-{i}" for i in range(4)), "missing_value-ocr-0", "additional-ocr-0"),
                       "backend/tests/test_ocr_positioned_ledger.py::test_downloads"),
    "apos-total": Route("Movimento sem controle após o fechamento", "PF12", ("after_total-ocr-0",)),
    "pertencimento": Route("Posição ou quantia de outra linha usada como movimento", "PF27",
                         (*(f"{kind}-ocr-0" for kind in OWNERSHIP), *(f"binding-ocr-{i}" for i in range(1, 9))),
                           "backend/tests/test_monetary_ownership.py::test_downloads"),
    "paginacao": Route("Vínculo e fechamento após redistribuir um livro entre páginas", "PF24",
                       (*[f"pagination-pdf-{i}" for i in range(1, 10)], "offsetting-pdf-5"),
                       "backend/tests/test_grouped_pagination.py::test_downloads_through_review"),
    "intervalos": Route("Divergência entre controles altera movimentos ou desaparece no total", "PF23",
                        tuple(f"{kind}-grid-{i}" for kind in ("anchored", "unanchored", "offsetting") for i in range(2)),
                        "backend/tests/test_bb_native_cells.py::test_signed_cells"),
    "componentes": Route("Perda de parcelas repetidas no grupo diário", "PF20",
                         ("components-pdf-0", "components-pdf-1"),
                         "backend/tests/test_statement_components.py::test_signed_components_repetitions_and_independent_partials"),
    "compensacao": Route("Erros de intervalos distintos se anulam no total", "PF12", ("compensating-pdf-0",)),
    "celulas": Route("Perda de texto entre linhas da mesma célula", "PF20",
                     tuple(f"{kind}-grid-{i}" for kind in ("cells", "neighbors") for i in range(3))),
    "abertura": Route("Abertura ou transporte vira crédito", "PF15", ("opening-csv-0", "opening-xlsx-0", "carry-pdf-1")),
    "saldo": Route("Posição substitui o valor movimentado", "PF16", ("balance-csv-1", "deposit-pdf-0", "sparse-pdf-1")),
    "escopo-saldo": Route("Abertura consolidada vira caixa", "PF21",
                          ("cash-grid-0", "combined-grid-0", "conflicting-grid-0")),
    "saldo-exportado": Route("Saldo sem lastro na entrega ou após revisão", "PF22",
                             ("cash-grid-0", "combined-grid-0", "conflicting-grid-0"),
                             "backend/tests/test_cash_balance_scope.py::test_scope_through_regeneration"),
    "sinal": Route("Histórico inverte direção explícita", "PF17",
                   ("direction-csv-0", "retype-pdf-1", "short_type-pdf-0",
                    "business_type-pdf-0", "business_type-pdf-1", "business_conflict-pdf-0")),
    "tipo-vazio": Route("Narrativa ocupa uma célula vazia", "PF12", ("empty_type-pdf-0", "business_empty-pdf-0")),
    "coluna-opcional": Route(
        "Coluna neutra desvia a leitura tipada", "PF05", ("optional_memo-pdf-1",),
        "backend/tests/test_statement_optional_columns.py::test_optional_heading_preserves_type_and_excludes_detached_snapshot",
    ),
    "associacao": Route(
        "Atributos migram entre ocorrências", "PF19",
        ("links-xlsx-0", "reference-pdf-0", "neighbors-grid-2", "document-grid-0", "document-grid-1"),
        "backend/tests/test_statement_scope.py::test_reference_comes_from_printed_cell_in_download",
    ),
    "pagina": Route("Perda na retomada após quebra de página", "PF20",
                    ("deposit-pdf-1", "carry-pdf-1", "daily-pdf-1", "daily-pdf-2")),
    "competencia": Route("Data abreviada migra para outro ano", "PF04", ("period-pdf-1", "period-pdf-2"),
                         "backend/tests/test_statement_year.py::test_short_dates_in_local_range"),
    "ano-ambiguo": Route("Mais de um ano elegível", "PF12", ("ambiguous_year-pdf-0",)),
    "patrimonio": Route("Posição patrimonial entra no caixa", "PF18", ("position-pdf-0", "portfolio-pdf-1", "resume-pdf-1"),
                        "backend/tests/test_itau_monthly_aggregate.py::test_monthly_cash_and_positions"),
    "contas": Route("Titulares incompatíveis na mesma grade", "PF07", ("owners-ocr-0",)),
    "efetivacao": Route("Estado da ocorrência e retomada da seção", "PF01",
                        ("pending-csv-0", "pending-xlsx-0", "pending_block-pdf-0", "cancel-csv-0", "cancel-xlsx-0",
                         "section-ocr-0", "notice-ocr-0", "timed_return-pdf-1", "group_return-pdf-2",
                         "execution_conflict-csv-1", "execution_conflict-xlsx-2")),
}
