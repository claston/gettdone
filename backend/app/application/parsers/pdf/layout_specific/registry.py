from __future__ import annotations

from dataclasses import dataclass, field

from app.application.parsers.pdf.layout_specific.asaas import AsaasLayoutParser
from app.application.parsers.pdf.layout_specific.banco_do_brasil_cdb import BancoDoBrasilCdbLayoutParser
from app.application.parsers.pdf.layout_specific.banco_do_brasil_rende_facil import (
    BancoDoBrasilRendeFacilLayoutParser,
)
from app.application.parsers.pdf.layout_specific.banco_do_nordeste import BancoDoNordesteLayoutParser
from app.application.parsers.pdf.layout_specific.banestes import BanestesLayoutParser
from app.application.parsers.pdf.layout_specific.banrisul import BanrisulLayoutParser
from app.application.parsers.pdf.layout_specific.bling import BlingLayoutParser
from app.application.parsers.pdf.layout_specific.bradesco_card_web import BradescoCardWebLayoutParser
from app.application.parsers.pdf.layout_specific.bradesco_net_empresa import BradescoNetEmpresaLayoutParser
from app.application.parsers.pdf.layout_specific.bradesco_unificado import BradescoUnificadoLayoutParser
from app.application.parsers.pdf.layout_specific.btg_pactual import BtgPactualLayoutParser
from app.application.parsers.pdf.layout_specific.btg_summary import BtgSummaryLayoutParser
from app.application.parsers.pdf.layout_specific.contract import (
    LayoutSpecificParseContext,
    LayoutSpecificParseResult,
    PdfLayoutParser,
)
from app.application.parsers.pdf.layout_specific.cora import CoraLayoutParser
from app.application.parsers.pdf.layout_specific.cresol import CresolLayoutParser
from app.application.parsers.pdf.layout_specific.digital_credit_card import DigitalCreditCardLayoutParser
from app.application.parsers.pdf.layout_specific.inter import InterLayoutParser
from app.application.parsers.pdf.layout_specific.itau import ItauLayoutParser
from app.application.parsers.pdf.layout_specific.iugu import IuguLayoutParser
from app.application.parsers.pdf.layout_specific.modern_accounts import ModernAccountLayoutParser
from app.application.parsers.pdf.layout_specific.nubank_daily import NubankDailyLayoutParser
from app.application.parsers.pdf.layout_specific.pagbank import PagBankLayoutParser
from app.application.parsers.pdf.layout_specific.santander_credit_card import SantanderCreditCardLayoutParser
from app.application.parsers.pdf.layout_specific.santander_statement import SantanderStatementLayoutParser
from app.application.parsers.pdf.layout_specific.sicoob import SicoobLayoutParser
from app.application.parsers.pdf.layout_specific.sicredi_columns import SicrediColumnLayoutParser
from app.application.parsers.pdf.layout_specific.sisprime import SisprimeLayoutParser
from app.application.parsers.pdf.layout_specific.stone import StoneLayoutParser
from app.application.parsers.pdf.layout_specific.topazio import TopazioLayoutParser
from app.application.parsers.pdf.layout_specific.trust_srm import TrustSrmLayoutParser
from app.application.parsers.pdf.layout_specific.unicred import UnicredLayoutParser
from app.application.parsers.pdf.layout_specific.wise import WiseLayoutParser
from app.application.parsers.pdf.layout_specific.xp_empresas import XpEmpresasLayoutParser
from app.application.parsers.pdf.models import _PdfLine


@dataclass(frozen=True, slots=True)
class PdfLayoutParserRegistry:
    parsers: tuple[PdfLayoutParser, ...]
    _by_layout_name: dict[str, PdfLayoutParser] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_layout_name: dict[str, PdfLayoutParser] = {}
        for parser in self.parsers:
            for layout_name in parser.layout_names:
                if layout_name in by_layout_name:
                    raise ValueError(f"PDF layout parser already registered: {layout_name}")
                by_layout_name[layout_name] = parser
        object.__setattr__(self, "_by_layout_name", by_layout_name)

    @property
    def registered_layout_names(self) -> frozenset[str]:
        return frozenset(self._by_layout_name)

    def parse(
        self,
        *,
        layout_name: str,
        lines: list[_PdfLine],
        context: LayoutSpecificParseContext,
    ) -> LayoutSpecificParseResult | None:
        parser = self._by_layout_name.get(layout_name)
        if parser is None:
            return None
        return parser.parse(layout_name=layout_name, lines=lines, context=context)


DEFAULT_PDF_LAYOUT_PARSER_REGISTRY = PdfLayoutParserRegistry(
    parsers=(
        AsaasLayoutParser(),
        BlingLayoutParser(),
        BancoDoBrasilCdbLayoutParser(),
        BancoDoBrasilRendeFacilLayoutParser(),
        SantanderCreditCardLayoutParser(),
        DigitalCreditCardLayoutParser(),
        BradescoCardWebLayoutParser(),
        SantanderStatementLayoutParser(),
        BradescoNetEmpresaLayoutParser(),
        BradescoUnificadoLayoutParser(),
        BancoDoNordesteLayoutParser(),
        BanestesLayoutParser(),
        BanrisulLayoutParser(),
        ItauLayoutParser(),
        InterLayoutParser(),
        IuguLayoutParser(),
        CoraLayoutParser(),
        CresolLayoutParser(),
        SicoobLayoutParser(),
        SicrediColumnLayoutParser(),
        UnicredLayoutParser(),
        TopazioLayoutParser(),
        BtgPactualLayoutParser(),
        BtgSummaryLayoutParser(),
        PagBankLayoutParser(),
        ModernAccountLayoutParser(),
        NubankDailyLayoutParser(),
        TrustSrmLayoutParser(),
        StoneLayoutParser(),
        SisprimeLayoutParser(),
        WiseLayoutParser(),
        XpEmpresasLayoutParser(),
    )
)
