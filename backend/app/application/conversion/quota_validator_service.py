from dataclasses import dataclass

from app.application.errors import QuotaExceededError
from app.application.office_billing import imported_without_conversion
from app.application.prepaid import CODE as PREPAID_INDIVIDUAL


@dataclass(frozen=True, slots=True)
class QuotaConsumptionResult:
    consumed_units: int
    quota_remaining: int


class QuotaValidatorService:
    def __init__(self, *, access_control_service) -> None:
        self.access_control_service = access_control_service

    def ensure_conversion_quota_available(self, *, identity, file_type=None, product='free') -> None:
        if imported_without_conversion(identity, file_type, product):
            return
        self.access_control_service.ensure_quota_available(identity, required_units=1)

    def consume_quota_for_conversion(
        self,
        *,
        identity,
        analysis,
        idempotency_key: str | None = None,
        product: str = 'free',
    ) -> QuotaConsumptionResult:
        if imported_without_conversion(identity, getattr(analysis, 'file_type', None), product):
            return QuotaConsumptionResult(0, self.access_control_service.get_remaining_quota(identity))
        consumed_units = self.resolve_consumed_units(identity=identity, analysis=analysis)
        if idempotency_key:
            quota_remaining = self.access_control_service.consume_quota(
                identity,
                consumed_units=consumed_units,
                idempotency_key=idempotency_key,
            )
        else:
            quota_remaining = self.access_control_service.consume_quota(
                identity,
                consumed_units=consumed_units,
            )
        return QuotaConsumptionResult(
            consumed_units=consumed_units,
            quota_remaining=quota_remaining,
        )

    def resolve_consumed_units(self, *, identity, analysis) -> int:
        if getattr(identity, "quota_mode", "conversion") != "pages":
            return 1
        pages_count = self._resolve_processed_pages(analysis)
        if getattr(identity, "plan_code", None) == PREPAID_INDIVIDUAL and not pages_count:
            raise QuotaExceededError
        return pages_count if pages_count is not None else 1

    def _resolve_processed_pages(self, analysis) -> int | None:
        metrics = getattr(analysis, "pdf_processing_metrics", None)
        if metrics is None:
            return None
        if isinstance(metrics, dict):
            page_count = int(metrics.get("page_count", 0) or 0)
        else:
            page_count = int(getattr(metrics, "page_count", 0) or 0)
        return page_count if page_count > 0 else None
