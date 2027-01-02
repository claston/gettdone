"""Coleta optativa de metadados operacionais. Sem acesso a conteúdo ou logs."""

import argparse
import hmac
import json
import os
import re
import stat
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

_ACL = """
$ErrorActionPreference = 'Stop'
$acl = Get-Acl -LiteralPath $env:PROSPECTIVE_DIRECTORY
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
if ($acl.GetOwner($sid.GetType()) -ne $sid -or !$acl.AreAccessRulesProtected) { exit 1 }
$inheritable = $false
foreach ($rule in $acl.GetAccessRules($true, $true, $sid.GetType())) {
    if ($rule.AccessControlType -eq 'Allow') {
        if ($rule.IdentityReference -ne $sid) { exit 1 }
        if (([int]$rule.InheritanceFlags -band 3) -eq 3 -and [int]$rule.PropagationFlags -eq 0) {
            $inheritable = $true
        }
    }
}
if (!$inheritable) { exit 1 }
"""


def check_private(directory: Path) -> None:
    """Require an existing, owner-only, local lab outside Git."""
    path = directory.absolute()
    if path.drive.startswith("\\\\") or ".." in path.parts or not path.is_dir():
        raise ValueError("Diretório local inválido")
    for parent in (path, *path.parents):
        if parent.is_symlink() or parent.is_junction() or os.path.lexists(parent / ".git"):
            raise ValueError("Use diretório próprio fora do Git e sem redirecionamento")
    if os.name == "nt":
        system = os.environ["SystemRoot"]
        shell = Path(system) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        try:
            result = subprocess.run(
                [str(shell), "-NoProfile", "-NonInteractive", "-Command", _ACL],
                env={"SystemRoot": system, "PROSPECTIVE_DIRECTORY": str(path)},
                timeout=10, capture_output=True, check=False,
            )
        except subprocess.TimeoutExpired:
            raise ValueError("Não foi possível verificar as permissões") from None
        protected = result.returncode == 0
    else:
        info = path.stat()
        protected = info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
    if not protected:
        raise ValueError("O laboratório precisa ser exclusivo do custodiante")


def window(start, end, now):
    a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if not a.tzinfo or not b.tzinfo or not now - timedelta(days=1) <= a < b <= now:
        raise ValueError("Janela inválida")
    return a, b


# Only project technical fields. The owner is used inside PostgreSQL for joins.
_HISTORY = """
 select {kind} kind, {event} event_id, {owner} owner_id, created_at::timestamptz at,
        file_sha256 doc, lower(trim(status)) status, layout_inference_name family,
        coalesce(nullif(error_subcode,''), error_code) reason,
        lower(trim(coalesce(error_code,''))) not in ('file_too_large','monthly_pages_quota_exceeded',
          'pages_limit_exceeded','quota_exceeded','weekly_quota_exceeded') admitted,
        document_type='bank_statement' and document_type_confidence>=0.70 bank,
        document_type in ('fiscal_invoice','bank_receipt','credit_card_statement','notary_receipt',
          'payment_report') and document_type_confidence>=0.70 competing,
        ocr_used::int=1 ocr, lower(ocr_engine) engine, pdf_representation='native_text' native,
        balance_consistency_failed::int>0 balance, quality_status='review' review,
        warning_types_json::text ~ '"partial_statement"' partial,
        (warning_types_json ~ '"(ocr_direction_from_printed_shape|ocr_merged_direction_separated|ocr_direction_normalized)"'
         or warning_types_json ~ '"amount_sign_from_(explicit_payment_label|explicit_pix_label|printed_balances)"') direction,
        {receipt} receipt_expiry
 from {table} where created_at::timestamptz >= %(start)s and created_at::timestamptz < %(end)s
"""
_QUERY = (
    "with history as ("
    + _HISTORY.format(kind="'anonymous'", event="id", owner="anonymous_fingerprint",
                      table="anonymous_conversion_events", receipt="null::timestamptz")
    + " union all "
    + _HISTORY.format(kind="'registered'", event="analysis_id", owner="user_id",
                      table="user_conversions", receipt="nullif(expires_at,'')::timestamptz")
    + """
), jobs as (
 select case when j.identity->>'identity_type'='user' then 'registered' else 'anonymous' end kind,
        j.identity->>'identity_id' owner_id, j.document->>'sha256_hex' doc,
        case when j.identity->>'identity_type'='user'
          then 'an_'||left(encode(sha256(convert_to(j.job_id,'UTF8')),'hex'),12)
          else 'anon_evt_'||left(encode(sha256(convert_to(j.job_id,'UTF8')),'hex'),24) end event_id,
        j.attempt_count tries, j.result_analysis_id aid,
        case when j.product='free' and j.document_deleted_at is null and j.status<>'expired'
          then least(j.expires_at,b.expires_at) end expires
 from conversion_jobs j join conversion_batches b on j.batch_id=b.batch_id
 where j.created_at >= %(start)s - interval '1 day' and j.created_at < %(end)s
       and j.identity->>'identity_type' in ('anonymous','user')
), events as (
 select identity_type kind, identity_id owner_id, processing_id,
        max(created_at::timestamptz) filter(where event_type='download') downloaded,
        max(created_at::timestamptz) filter(where event_type='transaction_edited') edited_at
 from product_events where created_at::timestamptz >= %(start)s and created_at::timestamptz < %(end)s
       and event_type in ('download','transaction_edited') group by 1,2,3
)
select h.kind||':'||h.event_id event, h.doc, h.at, h.status, h.family, h.reason,
       h.ocr, h.engine, h.native, h.balance, h.review, h.partial, h.direction,
       j.tries, case when j.expires is not null then least(j.expires,h.receipt_expiry) end expires,
       e.downloaded>=h.at download, e.edited_at>=h.at edited,
       h.admitted and coalesce(bool_or(h.bank) over w,false)
         and not coalesce(bool_or(h.competing) over w,false) eligible
from history h left join jobs j using(kind,owner_id,doc,event_id)
left join events e on e.kind=h.kind and e.owner_id=h.owner_id and
  e.processing_id=coalesce(j.aid,case when h.kind='registered' then h.event_id end)
window w as (partition by h.doc)
order by h.at, h.kind, h.event_id limit 1501
"""
)


def fetch(start, end):
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row

    with psycopg.connect(
        os.environ["PROSPECTIVE_DSN"], connect_timeout=6, sslmode="verify-full",
        application_name="prospective_inventory_ro", autocommit=True, prepare_threshold=None,
    ) as db:
        db.execute("BEGIN TRANSACTION READ ONLY")
        try:
            db.execute("SET LOCAL statement_timeout='1800ms'")
            db.execute("SET LOCAL lock_timeout='180ms'")
            db.execute("SET LOCAL idle_in_transaction_session_timeout='5s'")
            db.execute("SET LOCAL max_parallel_workers_per_gather=0")
            db.execute("SET LOCAL work_mem='4MB'")
            db.execute("SET LOCAL timezone='America/Sao_Paulo'")
            db.execute(sql.SQL("SET LOCAL search_path TO pg_catalog, {}, pg_temp").format(
                sql.Identifier(os.environ["PROSPECTIVE_SCHEMA"])
            ))
            if db.execute("SHOW transaction_read_only").fetchone() != ("on",):
                raise ValueError("Conexão insegura")
            active, locks = db.execute("""
                select count(*) filter(where state='active'), count(*) filter(where wait_event_type='Lock')
                from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid() and backend_type='client backend'
            """).fetchone()
            if active > 6 or locks:
                raise ValueError("Carga alta")
            with db.cursor(row_factory=dict_row) as cur:
                return cur.execute(_QUERY, {"start": start, "end": end}).fetchall()
        finally:
            db.execute("ROLLBACK")


def _result(status, reason):
    if status in {"sucesso", "success", "completed"}:
        return "accepted"
    if status in {"processando", "processing", "pending", "queued"}:
        return "pending"
    if reason == "financial_validation_failed":
        return "financial"
    if reason in {"no_transaction_row_pattern", "unsupported_table_layout"}:
        return "pattern"
    if reason in {"cross_page_transaction_split", "insufficient_text"}:
        return "reconstruction"
    if reason in {"ocr_financial_ambiguity", "ocr_service_unavailable", "ocr_busy", "ocr_timeout",
                  "ocr_dependency_missing", "pro_ocr_configuration", "pro_ocr_upload", "pro_ocr_analysis",
                  "ocr_file_size_limit", "ocr_pages_limit_exceeded"}:
        return "ocr"
    return "other"


def _route(row):
    if row["ocr"]:
        if row["engine"] in {"aws_textract", "textract"}:
            return "textract"
        if row["engine"] in {"tesseract", "paddle", "paddleocr"}:
            return "local"
    elif row["ocr"] is False and row["native"]:
        return "native"
    return "unknown"


def convert(rows, key):
    def alias(domain, value):
        return hmac.digest(key, (domain + "\0" + value).encode("utf-8"), "sha256").hex()

    if len(rows) > 1500 or len(key) != 32:
        raise ValueError("Chave ou volume inválido")
    attempts = set()
    batch = []
    for row in rows:
        if not row["event"] or row["event"] in attempts or not re.fullmatch("[a-f0-9]{64}", row["doc"] or ""):
            raise ValueError("Identidade ausente ou ambígua")
        attempts.add(row["event"])
        if not row["at"].tzinfo or (row["expires"] and not row["expires"].tzinfo):
            raise ValueError("Fuso ausente")
        flags = [k for k in ("balance", "direction", "partial", "review", "edited", "download") if row[k]]
        if row["reason"] in {"ocr_service_unavailable", "ocr_dependency_missing", "pro_ocr_configuration"}:
            flags.append("ocr_missing")
        batch.append(dict(
            attempt=alias("event", row["event"]), content=alias("doc", row["doc"]),
            family=alias("layout", row["family"]) if row["family"] else None, cluster=None,
            api=None, worker=None, at=row["at"].isoformat(),
            expires=row["expires"].isoformat() if row["expires"] else None,
            population="unknown", eligible=row["eligible"], result=_result(row["status"], row["reason"]),
            route=_route(row), flags=flags,
            evidence=["diagnostics"] if row["reason"] or any(row[k] for k in ("balance", "direction", "partial", "review")) else [],
            retries=max(0, (row["tries"] or 0)-1),
        ))
    return batch


def save(path, batch, key):
    check_private(path.parent)
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.json", path.name) or path.is_reserved():
        raise ValueError("Nome de lote inválido")
    with path.open("x", encoding="utf-8") as output:
        json.dump({"key_id": sha256(key).hexdigest(), "rows": batch}, output, allow_nan=False)
        output.flush()
        os.fsync(output.fileno())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--start", default="")
    parser.add_argument("--end", default="")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not args.authorized:
        print("Simulação. Nenhuma consulta ou gravação.")
        return 0
    try:
        if not args.output or not args.output.is_absolute() or os.path.lexists(args.output):
            raise ValueError("Destino ausente ou ocupado")
        check_private(args.output.parent)
        start, end = window(args.start, args.end, datetime.now(UTC))
        key = bytes.fromhex(os.environ["PROSPECTIVE_KEY"])
        if len(key) != 32:
            raise ValueError("Chave inválida")
        batch = convert(fetch(start, end), key)
        save(args.output, batch, key)
        print(f"Lote restrito. {len(batch)} registros.")
        return 0
    except Exception as exc:
        print(f"Coleta interrompida ({type(exc).__name__}). Não importe o lote.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
