from __future__ import annotations

from datetime import datetime
from typing import Callable

from app.application.active_plan_reader import read_active_user_plan as read_active_user_plan
from app.application.black_friday import CODES, PREPAID_CODE, add_months, is_available, seed_offers
from app.application.converter_team import PLAN as TEAM_PLAN
from app.application.errors import InvalidUserTokenError
from app.application.prepaid import CODE as PREPAID_INDIVIDUAL
from app.application.prepaid import has_commitment

PlanTuple = tuple[str, str, int, str, int, int, int, bool, int]

DEFAULT_PUBLIC_PLANS: tuple[PlanTuple, ...] = (
    ("essencial", "Essencial", 1, "BRL", 2990, 150, 6, True, 12),
    ("profissional", "Profissional", 1, "BRL", 3990, 300, 6, True, 12),
    ("escritorio", "Escritorio", 1, "BRL", 4990, 500, 6, True, 12),
)

MONTHLY_QUOTA_WINDOW_DAYS = 30
PAID_MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024
PAID_MAX_PAGES_PER_FILE = 100


def list_public_plans(
    conn,
    *,
    fetchall: Callable,
    true_value: bool | int,
    now: datetime,
) -> list[dict[str, str | int]]:
    rows = fetchall(
        conn,
        """
        SELECT * FROM plan_versions
        WHERE (is_public = ? OR code IN (?, ?, ?)) AND is_active = ?
        ORDER BY code ASC, version DESC
        """,
        (true_value, *CODES, true_value),
    )
    items: list[dict[str, str | int]] = []
    for row in rows:
        if row["code"] == PREPAID_INDIVIDUAL:
            continue
        if row["code"] == TEAM_PLAN and true_value is not True:
            continue
        if row["code"] != TEAM_PLAN and (str(row["code"]) in CODES) != is_available(now):
            continue
        items.append(
            {
                "id": str(row["id"]),
                "code": str(row["code"]),
                "name": str(row["name"]),
                "version": int(row["version"]),
                "currency": str(row["currency"]),
                "price_cents": int(row["price_cents"]),
                "billing_period": str(row["billing_period"]),
                "quota_mode": str(row["quota_mode"]),
                "quota_limit": int(row["quota_limit"]),
                "quota_window_days": int(row["quota_window_days"]),
                "max_upload_size_bytes": int(row["max_upload_size_bytes"]),
                "max_pages_per_file": int(row["max_pages_per_file"]),
                "max_pages_per_file_ocr": int(row["max_pages_per_file_ocr"]),
                "batch_conversion_enabled": bool(row["batch_conversion_enabled"]),
                "batch_max_files": int(row["batch_max_files"]),
                **({"team_seats": int(row["team_seats"])} if row["code"] == TEAM_PLAN else {}),
            }
        )
    return items


def activate_user_plan(
    conn,
    *,
    fetchone: Callable,
    execute: Callable,
    true_value: bool | int,
    user_id: str,
    plan_code: str,
    now_iso: str,
    subscription_id: str,
) -> dict[str, str | int]:
    normalized_code = str(plan_code or "").strip().lower()
    if not normalized_code:
        raise ValueError("plan_code is required")
    if normalized_code == PREPAID_INDIVIDUAL:
        raise ValueError("Confira o pagamento no pedido individual antes de liberar o acesso.")
    lock = " FOR NO KEY UPDATE" if true_value is True else ""
    if normalized_code == TEAM_PLAN:
        if true_value is not True:
            raise ValueError("O plano Equipe está indisponível para ativação.")
        lock = " FOR UPDATE"
    if fetchone(conn, "SELECT id FROM users WHERE id = ?" + lock, (user_id,)) is None:
        raise InvalidUserTokenError
    if true_value is True and has_commitment(conn, user_id, datetime.fromisoformat(now_iso)):
        raise ValueError("Há um pedido ou período individual em andamento. Confira a conta antes da troca.")
    if normalized_code == TEAM_PLAN:
        current = read_active_user_plan(conn, fetchone=fetchone, user_id=user_id, now=datetime.fromisoformat(now_iso))
        if current and current["code"] == TEAM_PLAN:
            return {key: current[key] for key in ("code", "name", "version", "quota_mode", "quota_limit")}

    plan = fetchone(
        conn,
        """
        SELECT
          id,
          code,
          name,
          version,
          quota_mode,
          quota_limit,
          quota_window_days,
          max_upload_size_bytes,
          max_pages_per_file,
          max_pages_per_file_ocr,
          batch_conversion_enabled,
          batch_max_files
        FROM plan_versions
        WHERE code = ? AND is_active = ?
        ORDER BY version DESC
        LIMIT 1
        """,
        (normalized_code, true_value),
    )
    if plan is None:
        raise ValueError("plan not found")
    result = {key: plan[key] for key in ("code", "name", "version", "quota_mode", "quota_limit")}

    ends_at = add_months(datetime.fromisoformat(now_iso), 3).isoformat() if normalized_code == PREPAID_CODE else None
    execute(
        conn,
        """
        UPDATE user_plan_subscriptions
        SET status = 'ended', ended_at = ?
        WHERE user_id = ? AND status = 'active'
        """,
        (now_iso, user_id),
    )
    execute(
        conn,
        """
        INSERT INTO user_plan_subscriptions (
          id,
          user_id,
          plan_version_id,
          status,
          started_at,
          ended_at
        )
        VALUES (?, ?, ?, 'active', ?, ?)
        """,
        (subscription_id, user_id, str(plan["id"]), now_iso, ends_at),
    )
    if normalized_code == TEAM_PLAN:
        return result
    execute(
        conn,
        """
        INSERT INTO usage (
          identity_type,
          identity_id,
          used_count,
          quota_limit,
          updated_at,
          window_started_at
        )
        VALUES (?, ?, 0, ?, ?, ?)
        ON CONFLICT(identity_type, identity_id)
        DO UPDATE SET
          used_count=excluded.used_count,
          quota_limit=excluded.quota_limit,
          updated_at=excluded.updated_at,
          window_started_at=excluded.window_started_at
        """,
        ("user", user_id, int(plan["quota_limit"]), now_iso, now_iso),
    )
    return result


def seed_default_public_plans(
    conn,
    *,
    fetchone: Callable,
    execute: Callable,
    now_iso: str,
    true_value: bool | int,
) -> None:
    seed_offers(conn, execute=execute, now_iso=now_iso, true_value=true_value)
    for (
        code,
        name,
        version,
        currency,
        price_cents,
        quota_limit,
        max_pages_per_file_ocr,
        batch_conversion_enabled,
        batch_max_files,
    ) in DEFAULT_PUBLIC_PLANS:
        existing_version = fetchone(
            conn,
            """
            SELECT id
            FROM plan_versions
            WHERE code = ? AND version = ?
            LIMIT 1
            """,
            (code, version),
        )
        if existing_version is not None:
            continue
        execute(
            conn,
            """
            INSERT INTO plan_versions (
              id,
              code,
              name,
              version,
              currency,
              price_cents,
              billing_period,
              quota_mode,
              quota_limit,
              quota_window_days,
              max_upload_size_bytes,
              max_pages_per_file,
              max_pages_per_file_ocr,
              batch_conversion_enabled,
              batch_max_files,
              is_public,
              is_active,
              created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"plan_{code}_v{version}",
                code,
                name,
                version,
                currency,
                price_cents,
                "monthly",
                "pages",
                quota_limit,
                MONTHLY_QUOTA_WINDOW_DAYS,
                PAID_MAX_UPLOAD_SIZE_BYTES,
                PAID_MAX_PAGES_PER_FILE,
                max_pages_per_file_ocr,
                batch_conversion_enabled,
                batch_max_files,
                true_value,
                true_value,
                now_iso,
            ),
        )
