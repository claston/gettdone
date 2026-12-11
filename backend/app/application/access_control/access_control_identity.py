from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING
from uuid import uuid4

from app.application import converter_team
from app.application.black_friday import CODES
from app.application.errors import InvalidUserTokenError
from app.application.safe_redirect import safe_next_path

if TYPE_CHECKING:
    from app.application.access_control import AccessControlService, IdentityContext


class AccessControlIdentityComponent:
    def __init__(self, service: AccessControlService) -> None:
        self._service = service

    def resolve_identity(
        self,
        anonymous_fingerprint: str | None,
        user_token: str | None,
    ) -> IdentityContext:
        service = self._service
        if user_token:
            user_id = service._decode_token(user_token)
            if not service._user_exists(user_id):
                raise InvalidUserTokenError
            team_plan = converter_team.active_plan(service, user_id)
            active_plan = team_plan or service._read_active_user_plan(user_id=user_id)
            if active_plan and active_plan["code"] == converter_team.PLAN and not team_plan:
                active_plan = None
            if active_plan is not None:
                cap = team_plan["page_cap"] if team_plan else None
                return service._identity_context_factory(
                    identity_type="user",
                    identity_id=user_id,
                    quota_limit=int(cap if cap is not None else active_plan["quota_limit"]),
                    quota_mode=str(active_plan["quota_mode"]),
                    quota_window_days=int(active_plan["quota_window_days"]),
                    max_upload_size_bytes=int(active_plan["max_upload_size_bytes"]),
                    max_pages_per_file=int(active_plan["max_pages_per_file"]),
                    max_pages_per_file_ocr=int(active_plan["max_pages_per_file_ocr"]),
                    plan_code=str(active_plan["code"]),
                    plan_name=str(active_plan["name"]),
                    batch_conversion_enabled=bool(active_plan["batch_conversion_enabled"]),
                    batch_max_files=int(active_plan["batch_max_files"]),
                    quota_anchor_at=active_plan.get("started_at") if team_plan or active_plan["code"] in CODES else None,
                    team_subscription_id=team_plan["subscription_id"] if team_plan else None,
                )
            return service._identity_context_factory(
                identity_type="user",
                identity_id=user_id,
                quota_limit=service.registered_quota_limit,
                quota_mode="conversion",
                quota_window_days=service.quota_window_days,
            )

        fingerprint = (anonymous_fingerprint or "").strip()
        if not fingerprint:
            raise InvalidUserTokenError
        anon_id = service._ensure_anonymous_identity(fingerprint)
        return service._identity_context_factory(
            identity_type="anonymous",
            identity_id=anon_id,
            quota_limit=service.anonymous_quota_limit,
            quota_mode="conversion",
            quota_window_days=service.quota_window_days,
        )

    def create_google_oauth_state(
        self,
        *,
        next_path: str,
        ttl_seconds: int = 600,
        flow_mode: str = "login",
        terms_accepted: bool = False,
        product_updates_opt_in: bool = False,
        product_updates_consent_version: int | None = None,
    ) -> tuple[str, str]:
        normalized_flow = "signup" if str(flow_mode or "").strip().lower() == "signup" else "login"
        flow_marker = "s" if normalized_flow == "signup" else "l"
        terms_marker = "1" if terms_accepted else "0"
        opt_in_marker = "1" if product_updates_opt_in else "0"
        consent_version_marker = ""
        if product_updates_opt_in and product_updates_consent_version is not None:
            consent_version_marker = f"v{max(1, int(product_updates_consent_version))}"
        state = (
            f"gst_{flow_marker}{terms_marker}{opt_in_marker}{consent_version_marker}_"
            f"{secrets.token_urlsafe(24)}"
        )
        code_verifier = secrets.token_urlsafe(64)
        now = self._service.now_provider()
        expires_at = (now + timedelta(seconds=max(60, int(ttl_seconds)))).isoformat()
        with self._service._lock:
            with self._service._connect() as conn:
                self._service._execute(
                    conn,
                    """
                    INSERT INTO google_oauth_states (
                        state,
                        code_verifier,
                        next_path,
                        created_at,
                        expires_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        state,
                        code_verifier,
                        self._service._normalize_next_path(next_path),
                        now.isoformat(),
                        expires_at,
                    ),
                )
                conn.commit()
        return state, code_verifier

    def consume_google_oauth_state(self, *, state: str) -> dict[str, str | bool | int | None] | None:
        normalized_state = state.strip()
        if not normalized_state:
            return None
        now = self._service.now_provider()
        with self._service._lock:
            with self._service._connect() as conn:
                row = self._service._fetchone(
                    conn,
                    """
                    SELECT state, code_verifier, next_path, expires_at
                    FROM google_oauth_states
                    WHERE state = ?
                    """,
                    (normalized_state,),
                )
                self._service._execute(conn, "DELETE FROM google_oauth_states WHERE state = ?", (normalized_state,))
                self._service._execute(conn, "DELETE FROM google_oauth_states WHERE expires_at < ?", (now.isoformat(),))
                conn.commit()

        if row is None:
            return None

        expires_at_raw = str(row["expires_at"] or "").strip()
        if not expires_at_raw:
            return None
        try:
            expires_at = datetime.fromisoformat(expires_at_raw)
        except ValueError:
            return None
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < now:
            return None

        metadata = self._parse_google_oauth_state(str(row["state"]))
        return {
            "state": str(row["state"]),
            "code_verifier": str(row["code_verifier"]),
            "next_path": self._service._normalize_next_path(str(row["next_path"])),
            "flow_mode": metadata.get("flow_mode", "login"),
            "terms_accepted": metadata.get("terms_accepted", False),
            "product_updates_opt_in": metadata.get("product_updates_opt_in", False),
            "product_updates_consent_version": metadata.get("product_updates_consent_version"),
        }

    def _parse_google_oauth_state(self, state: str) -> dict[str, str | bool | int | None]:
        raw = str(state or "").strip()
        if raw.startswith("gst_") and len(raw) >= 10:
            metadata = raw[4:].split("_", 1)[0]
            if len(metadata) >= 3:
                flow_mode = "signup" if metadata[0] == "s" else "login"
                opted_in = metadata[2] == "1"
                consent_version = 1 if opted_in else None
                version_marker = metadata[3:]
                if opted_in and version_marker.startswith("v") and version_marker[1:].isdigit():
                    consent_version = max(1, int(version_marker[1:]))
                return {
                    "flow_mode": flow_mode,
                    "terms_accepted": metadata[1] == "1",
                    "product_updates_opt_in": opted_in,
                    "product_updates_consent_version": consent_version,
                }
        return {
            "flow_mode": "login",
            "terms_accepted": False,
            "product_updates_opt_in": False,
            "product_updates_consent_version": None,
        }

    def ensure_anonymous_identity(self, fingerprint: str) -> str:
        service = self._service
        now = service.now_provider().isoformat()
        with service._lock:
            with service._connect() as conn:
                existing = service._fetchone(
                    conn,
                    "SELECT id FROM anonymous_identities WHERE fingerprint = ?",
                    (fingerprint,),
                )
                if existing is not None:
                    anon_id = str(existing["id"])
                    service._execute(
                        conn,
                        "UPDATE anonymous_identities SET last_seen_at = ? WHERE id = ?",
                        (now, anon_id),
                    )
                    conn.commit()
                    return anon_id
                anon_id = f"anon_{uuid4().hex[:12]}"
                service._execute(
                    conn,
                    """
                    INSERT INTO anonymous_identities (id, fingerprint, created_at, last_seen_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (anon_id, fingerprint, now, now),
                )
                conn.commit()
                return anon_id

    def anonymous_identity_exists(self, fingerprint: str) -> bool:
        return self.get_anonymous_identity_id(fingerprint) is not None

    def get_anonymous_identity_id(self, fingerprint: str) -> str | None:
        normalized = str(fingerprint or "").strip()
        if not normalized:
            return None
        with self._service._lock:
            with self._service._connect() as conn:
                row = self._service._fetchone(
                    conn,
                    "SELECT id FROM anonymous_identities WHERE fingerprint = ?",
                    (normalized,),
                )
        if row is None:
            return None
        return str(row["id"])

    def get_anonymous_fingerprint(self, identity_id: str) -> str | None:
        normalized = str(identity_id or "").strip()
        if not normalized:
            return None
        with self._service._lock:
            with self._service._connect() as conn:
                row = self._service._fetchone(
                    conn,
                    "SELECT fingerprint FROM anonymous_identities WHERE id = ?",
                    (normalized,),
                )
        if row is None:
            return None
        return str(row["fingerprint"])

    @staticmethod
    def generate_anonymous_fingerprint() -> str:
        return f"afp_{secrets.token_urlsafe(24)}"

    def normalize_next_path(self, next_path: str | None) -> str:
        return safe_next_path(next_path)
