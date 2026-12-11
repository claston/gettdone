from __future__ import annotations

import time
from typing import TYPE_CHECKING
from uuid import uuid4

from app.application.anonymous_conversion_history import (
    record_anonymous_conversion_event as record_anonymous_conversion_event_query,
)
from app.application.black_friday import catalog_cache_seconds, is_available
from app.application.checkout_management import (
    create_checkout_intent as create_checkout_intent_query,
)
from app.application.checkout_management import (
    list_checkout_intent_events_for_admin as list_checkout_intent_events_for_admin_query,
)
from app.application.checkout_management import (
    list_checkout_intents_for_admin as list_checkout_intents_for_admin_query,
)
from app.application.checkout_management import (
    list_open_checkout_intents_for_user as list_open_checkout_intents_for_user_query,
)
from app.application.checkout_management import (
    mark_checkout_intent_awaiting_payment as mark_checkout_intent_awaiting_payment_query,
)
from app.application.checkout_management import (
    mark_checkout_intent_released_by_id as mark_checkout_intent_released_by_id_query,
)
from app.application.checkout_management import (
    mark_latest_checkout_intent_released_for_user_plan as mark_latest_checkout_intent_released_for_user_plan_query,
)
from app.application.checkout_management import (
    read_checkout_intent_by_id as read_checkout_intent_by_id_query,
)
from app.application.checkout_management import (
    read_checkout_intent_for_user as read_checkout_intent_for_user_query,
)
from app.application.checkout_management import (
    read_latest_checkout_intent_for_user as read_latest_checkout_intent_for_user_query,
)
from app.application.conversion_history import (
    list_user_conversions as list_user_conversions_query,
)
from app.application.conversion_history import (
    record_user_conversion as record_user_conversion_query,
)
from app.application.plan_management import (
    activate_user_plan as activate_user_plan_query,
)
from app.application.plan_management import (
    list_public_plans as list_public_plans_query,
)

if TYPE_CHECKING:
    from app.application.access_control import AccessControlService


class AccessControlCheckoutComponent:
    def __init__(self, service: AccessControlService) -> None:
        self._service = service

    def record_user_conversion(
        self,
        *,
        user_id: str,
        processing_id: str,
        filename: str,
        model: str,
        conversion_type: str,
        status: str,
        transactions_count: int | None,
        pages_count: int | None = None,
        scanned_likely: bool | None = None,
        ocr_used: bool = False,
        ocr_pages_processed: int = 0,
        duration_ms: int = 0,
        error_code: str | None = None,
        error_stage: str | None = None,
        error_subcode: str | None = None,
        exception_class: str | None = None,
        layout_inference_name: str | None = None,
        layout_inference_confidence: float | None = None,
        selected_parser: str | None = None,
        parser_selection_reason: str | None = None,
        pdf_page_count: int | None = None,
        extracted_char_count: int | None = None,
        ocr_attempted: bool = False,
        ocr_engine: str | None = None,
        file_sha256: str | None = None,
        statement_period: dict[str, str] | None = None,
        canonical_warning_transactions_count: int = 0,
        balance_consistency_failed: int = 0,
        parser_confidence_band: str | None = None,
        parser_coverage_rate: float | None = None,
        warning_types: list[str] | None = None,
        failure_diagnostics: dict[str, object] | None = None,
        quality_issues: list[dict[str, object]] | None = None,
        canonical_capture_status: str | None = None,
        canonical_capture_reason: str | None = None,
        document_type: str | None = None,
        document_type_confidence: float | None = None,
        document_classification_version: str | None = None,
        document_processing_decision: str | None = None,
        document_classification_evidence: list[str] | None = None,
        pdf_representation: str | None = None,
        pdf_creation_method: str | None = None,
        pdf_representation_confidence: float | None = None,
        pdf_classification_version: str | None = None,
        pdf_classification_evidence: list[str] | None = None,
        created_at: str | None = None,
        expires_at: str | None = None,
        team_charge: tuple[str, str] | None = None,
    ) -> None:
        with self._service._lock:
            with self._service._connect() as conn:
                record_user_conversion_query(
                    conn,
                    team_charge=team_charge,
                    execute=self._service._execute,
                    now_iso=self._service.now_provider().isoformat(),
                    user_id=user_id,
                    processing_id=processing_id,
                    filename=filename,
                    model=model,
                    conversion_type=conversion_type,
                    status=status,
                    transactions_count=transactions_count,
                    pages_count=pages_count,
                    scanned_likely=scanned_likely,
                    ocr_used=ocr_used,
                    ocr_pages_processed=ocr_pages_processed,
                    duration_ms=duration_ms,
                    error_code=error_code,
                    error_stage=error_stage,
                    error_subcode=error_subcode,
                    exception_class=exception_class,
                    layout_inference_name=layout_inference_name,
                    layout_inference_confidence=layout_inference_confidence,
                    selected_parser=selected_parser,
                    parser_selection_reason=parser_selection_reason,
                    pdf_page_count=pdf_page_count,
                    extracted_char_count=extracted_char_count,
                    ocr_attempted=ocr_attempted,
                    ocr_engine=ocr_engine,
                    file_sha256=file_sha256,
                    statement_period=statement_period,
                    canonical_warning_transactions_count=canonical_warning_transactions_count,
                    balance_consistency_failed=balance_consistency_failed,
                    parser_confidence_band=parser_confidence_band,
                    parser_coverage_rate=parser_coverage_rate,
                    warning_types=warning_types,
                    failure_diagnostics=failure_diagnostics,
                    quality_issues=quality_issues,
                    canonical_capture_status=canonical_capture_status,
                    canonical_capture_reason=canonical_capture_reason,
                    document_type=document_type,
                    document_type_confidence=document_type_confidence,
                    document_classification_version=document_classification_version,
                    document_processing_decision=document_processing_decision,
                    document_classification_evidence=document_classification_evidence,
                    pdf_representation=pdf_representation,
                    pdf_creation_method=pdf_creation_method,
                    pdf_representation_confidence=pdf_representation_confidence,
                    pdf_classification_version=pdf_classification_version,
                    pdf_classification_evidence=pdf_classification_evidence,
                    created_at=created_at,
                    expires_at=expires_at,
                )
                conn.commit()

    def list_user_conversions(self, *, user_id: str, limit: int = 20) -> list[dict[str, str | int]]:
        with self._service._lock:
            with self._service._connect() as conn:
                return list_user_conversions_query(
                    conn,
                    fetchall=self._service._fetchall,
                    now_provider=self._service.now_provider,
                    user_id=user_id,
                    limit=limit,
                )

    def record_anonymous_conversion_event(
        self,
        *,
        event_id: str,
        anonymous_fingerprint: str,
        filename: str,
        model: str,
        conversion_type: str,
        status: str,
        transactions_count: int | None,
        pages_count: int | None,
        scanned_likely: bool | None,
        ocr_used: bool,
        ocr_pages_processed: int,
        duration_ms: int,
        canonical_warning_transactions_count: int = 0,
        balance_consistency_failed: int = 0,
        error_code: str | None = None,
        error_stage: str | None = None,
        error_subcode: str | None = None,
        exception_class: str | None = None,
        layout_inference_name: str | None = None,
        layout_inference_confidence: float | None = None,
        selected_parser: str | None = None,
        parser_selection_reason: str | None = None,
        pdf_page_count: int | None = None,
        extracted_char_count: int | None = None,
        ocr_attempted: bool = False,
        ocr_engine: str | None = None,
        file_sha256: str | None = None,
        statement_period: dict[str, str] | None = None,
        parser_confidence_band: str | None = None,
        parser_coverage_rate: float | None = None,
        warning_types: list[str] | None = None,
        failure_diagnostics: dict[str, object] | None = None,
        quality_issues: list[dict[str, object]] | None = None,
        canonical_capture_status: str | None = None,
        canonical_capture_reason: str | None = None,
        document_type: str | None = None,
        document_type_confidence: float | None = None,
        document_classification_version: str | None = None,
        document_processing_decision: str | None = None,
        document_classification_evidence: list[str] | None = None,
        pdf_representation: str | None = None,
        pdf_creation_method: str | None = None,
        pdf_representation_confidence: float | None = None,
        pdf_classification_version: str | None = None,
        pdf_classification_evidence: list[str] | None = None,
    ) -> None:
        with self._service._lock:
            with self._service._connect() as conn:
                record_anonymous_conversion_event_query(
                    conn,
                    execute=self._service._execute,
                    event_id=event_id,
                    created_at=self._service.now_provider().isoformat(),
                    anonymous_fingerprint=anonymous_fingerprint,
                    filename=filename,
                    model=model,
                    conversion_type=conversion_type,
                    status=status,
                    transactions_count=transactions_count,
                    pages_count=pages_count,
                    scanned_likely=scanned_likely,
                    ocr_used=ocr_used,
                    ocr_pages_processed=ocr_pages_processed,
                    duration_ms=duration_ms,
                    canonical_warning_transactions_count=canonical_warning_transactions_count,
                    balance_consistency_failed=balance_consistency_failed,
                    error_code=error_code,
                    error_stage=error_stage,
                    error_subcode=error_subcode,
                    exception_class=exception_class,
                    layout_inference_name=layout_inference_name,
                    layout_inference_confidence=layout_inference_confidence,
                    selected_parser=selected_parser,
                    parser_selection_reason=parser_selection_reason,
                    pdf_page_count=pdf_page_count,
                    extracted_char_count=extracted_char_count,
                    ocr_attempted=ocr_attempted,
                    ocr_engine=ocr_engine,
                    file_sha256=file_sha256,
                    statement_period=statement_period,
                    parser_confidence_band=parser_confidence_band,
                    parser_coverage_rate=parser_coverage_rate,
                    warning_types=warning_types,
                    failure_diagnostics=failure_diagnostics,
                    quality_issues=quality_issues,
                    canonical_capture_status=canonical_capture_status,
                    canonical_capture_reason=canonical_capture_reason,
                    document_type=document_type,
                    document_type_confidence=document_type_confidence,
                    document_classification_version=document_classification_version,
                    document_processing_decision=document_processing_decision,
                    document_classification_evidence=document_classification_evidence,
                    pdf_representation=pdf_representation,
                    pdf_creation_method=pdf_creation_method,
                    pdf_representation_confidence=pdf_representation_confidence,
                    pdf_classification_version=pdf_classification_version,
                    pdf_classification_evidence=pdf_classification_evidence,
                )
                conn.commit()

    def list_public_plans(self) -> list[dict[str, str | int]]:
        with self._service._lock:
            now = self._service.now_provider()
            phase = is_available(now)
            if getattr(self, "_catalog_phase", None) != phase:
                self._service._public_plans_cache = None
            self._catalog_phase = phase
            cache = self._service._public_plans_cache
            now_monotonic = time.monotonic()
            if cache is not None and cache[0] > now_monotonic:
                return [dict(item) for item in cache[1]]
            with self._service._connect() as conn:
                plans = list_public_plans_query(
                    conn,
                    fetchall=self._service._fetchall,
                    true_value=self._service._true_value(),
                    now=now,
                )
            if self._service.public_plans_cache_ttl_seconds > 0:
                expires_at = now_monotonic + catalog_cache_seconds(now, self._service.public_plans_cache_ttl_seconds)
                self._service._public_plans_cache = (expires_at, tuple(dict(item) for item in plans))
            return plans

    def activate_user_plan(
        self,
        *,
        user_id: str,
        plan_code: str,
        actor_kind: str = "system",
        actor_user_id: str | None = None,
    ) -> dict[str, str | int]:
        now_iso = self._service.now_provider().isoformat()

        with self._service._lock:
            with self._service._connect() as conn:
                activated = activate_user_plan_query(
                    conn,
                    fetchone=self._service._fetchone,
                    execute=self._service._execute,
                    true_value=self._service._true_value(),
                    user_id=user_id,
                    plan_code=plan_code,
                    now_iso=now_iso,
                    subscription_id=f"sub_{uuid4().hex[:16]}",
                )
                released_intent_id = mark_latest_checkout_intent_released_for_user_plan_query(
                    conn,
                    fetchone=self._service._fetchone,
                    execute=self._service._execute,
                    now_iso=now_iso,
                    user_id=user_id,
                    plan_code=plan_code,
                )
                if released_intent_id:
                    self._service._append_checkout_intent_event_with_conn(
                        conn,
                        intent_id=released_intent_id,
                        event_type="PLAN_RELEASED",
                        event_message="Plan released for user.",
                        actor_kind=actor_kind,
                        actor_user_id=actor_user_id,
                        payload={
                            "user_id": user_id,
                            "plan_code": plan_code,
                        },
                        created_at=now_iso,
                    )
                conn.commit()
                self._service._invalidate_active_plan_cache(user_id)
        return activated

    def create_checkout_intent(
        self,
        *,
        user_id: str | None,
        plan_code: str,
        customer_name: str,
        customer_email: str,
        customer_whatsapp: str,
        customer_document: str | None = None,
        customer_notes: str | None = None,
    ) -> dict[str, str | int]:
        now_iso = self._service.now_provider().isoformat()
        intent_id = f"chk_{uuid4().hex[:16]}"
        with self._service._lock:
            with self._service._connect() as conn:
                intent = create_checkout_intent_query(
                    conn,
                    fetchone=self._service._fetchone,
                    execute=self._service._execute,
                    true_value=self._service._true_value(),
                    now_iso=now_iso,
                    intent_id=intent_id,
                    user_id=user_id,
                    plan_code=plan_code,
                    customer_name=customer_name,
                    customer_email=customer_email,
                    customer_whatsapp=customer_whatsapp,
                    customer_document=customer_document,
                    customer_notes=customer_notes,
                )
                from app.application.purchase_flow import PurchaseFlow

                self._service._execute(conn, "UPDATE checkout_intents SET terms_accepted_at = ? WHERE id = ?",
                                       (now_iso, intent_id))
                flow = PurchaseFlow(self._service)
                flow.enqueue(conn, intent_id, "admin_receipt")
                flow.enqueue(conn, intent_id, "customer_receipt")
                self._service._append_checkout_intent_event_with_conn(
                    conn,
                    intent_id=str(intent["id"]),
                    event_type="ORDER_REQUESTED",
                    event_message="Checkout order requested.",
                    actor_kind="customer",
                    actor_user_id=user_id,
                    payload={
                        "plan_code": str(intent["plan_code"]),
                        "customer_email": customer_email,
                    },
                    created_at=now_iso,
                )
                conn.commit()
        return intent

    def read_checkout_intent_for_user(
        self,
        *,
        intent_id: str,
        user_id: str,
        customer_email: str | None = None,
    ) -> dict[str, str | int | None] | None:
        with self._service._lock:
            with self._service._connect() as conn:
                return read_checkout_intent_for_user_query(
                    conn,
                    fetchone=self._service._fetchone,
                    intent_id=intent_id,
                    user_id=user_id,
                    customer_email=customer_email,
                )

    def read_latest_checkout_intent_for_user(
        self,
        *,
        user_id: str,
        customer_email: str | None = None,
    ) -> dict[str, str | int | None] | None:
        with self._service._lock:
            with self._service._connect() as conn:
                return read_latest_checkout_intent_for_user_query(
                    conn,
                    fetchone=self._service._fetchone,
                    user_id=user_id,
                    customer_email=customer_email,
                )

    def list_open_checkout_intents_for_user(
        self, *, user_id: str, customer_email: str | None = None,
    ) -> list[dict]:
        with self._service._lock:
            with self._service._connect() as conn:
                return list_open_checkout_intents_for_user_query(
                    conn, fetchall=self._service._fetchall, user_id=user_id, customer_email=customer_email,
                )

    def mark_checkout_intent_awaiting_payment(
        self,
        *,
        intent_id: str,
        payment_link: str,
        actor_kind: str = "system",
        actor_user_id: str | None = None,
    ) -> dict[str, str | int | None]:
        now_iso = self._service.now_provider().isoformat()
        with self._service._lock:
            with self._service._connect() as conn:
                intent = mark_checkout_intent_awaiting_payment_query(
                    conn,
                    fetchone=self._service._fetchone,
                    execute=self._service._execute,
                    now_iso=now_iso,
                    intent_id=intent_id,
                    payment_link=payment_link,
                )
                self._service._append_checkout_intent_event_with_conn(
                    conn,
                    intent_id=str(intent["id"]),
                    event_type="PAYMENT_LINK_SENT",
                    event_message="Payment link sent to customer.",
                    actor_kind=actor_kind,
                    actor_user_id=actor_user_id,
                    payload={
                        "payment_link": payment_link,
                    },
                    created_at=now_iso,
                )
                conn.commit()
                return intent

    def read_checkout_intent_by_id(self, *, intent_id: str) -> dict[str, str | int | None] | None:
        with self._service._lock:
            with self._service._connect() as conn:
                return read_checkout_intent_by_id_query(
                    conn,
                    fetchone=self._service._fetchone,
                    intent_id=intent_id,
                )

    def mark_checkout_intent_released_by_id(
        self,
        *,
        intent_id: str,
        actor_kind: str = "system",
        actor_user_id: str | None = None,
    ) -> dict[str, str | int | None]:
        now_iso = self._service.now_provider().isoformat()
        with self._service._lock:
            with self._service._connect() as conn:
                intent = mark_checkout_intent_released_by_id_query(
                    conn,
                    fetchone=self._service._fetchone,
                    execute=self._service._execute,
                    now_iso=now_iso,
                    intent_id=intent_id,
                )
                self._service._append_checkout_intent_event_with_conn(
                    conn,
                    intent_id=str(intent["id"]),
                    event_type="PLAN_RELEASED",
                    event_message="Plan released for user.",
                    actor_kind=actor_kind,
                    actor_user_id=actor_user_id,
                    payload={
                        "plan_code": str(intent["plan_code"]),
                    },
                    created_at=now_iso,
                )
                conn.commit()
                return intent

    def list_checkout_intents_for_admin(
        self,
        *,
        statuses: tuple[str, ...] | None = None,
        query: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[dict[str, str | int | None]], int]:
        with self._service._lock:
            with self._service._connect() as conn:
                return list_checkout_intents_for_admin_query(
                    conn,
                    fetchall=self._service._fetchall,
                    fetchone=self._service._fetchone,
                    statuses=statuses,
                    query=query,
                    limit=limit,
                    offset=offset,
                )

    def list_checkout_intent_events_for_admin(
        self,
        *,
        intent_id: str,
        limit: int = 100,
    ) -> list[dict[str, str | None]]:
        with self._service._lock:
            with self._service._connect() as conn:
                return list_checkout_intent_events_for_admin_query(
                    conn,
                    fetchall=self._service._fetchall,
                    intent_id=intent_id,
                    limit=limit,
                )
