"""Version-bound consent over existing canonical UUIDs, never another ledger."""
import json
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.application.canonical_identity import _PostgresTransactionDb
from app.application.canonical_movements import MovementScope
from app.application.canonical_pro import CanonicalProService
from app.application.errors import AnalysisEditConflictError, AnalysisNotFoundError
from app.application.financial_preparation import acceptance_blockers, acceptance_fingerprint
from app.application.received_statements import ReceivedStatements


class FinancialIncorporations:
    def __init__(self, repository):
        self.repo = repository

    def _owner(self, conn, actor, *, write=True):
        owner = conn.execute(f'''SELECT o.id FROM {self.repo.p}pro_organizations o
            JOIN {self.repo.p}users u ON u.id=o.owner_user_id AND u.is_active
            JOIN {self.repo.p}financial_preparation_capabilities c ON c.organization_id=o.id
            WHERE o.owner_user_id=%s''', (actor,)).fetchone()
        if not owner:
            raise AnalysisNotFoundError
        # Same coordination as fiscal allocation, before any source row lock.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                     (self.repo.schema + ":pro-fiscal:" + owner["id"],))
        active = conn.execute(f'''SELECT u.id FROM {self.repo.p}users u JOIN {self.repo.p}pro_organizations o
            ON o.owner_user_id=u.id WHERE u.id=%s AND u.is_active AND o.id=%s FOR SHARE OF u,o''',
            (actor, owner["id"])).fetchone()
        if not active:
            raise AnalysisNotFoundError
        CanonicalProService(self.repo, None).assert_entitled(conn, actor, read_only=not write, lock=write)
        return owner["id"]

    def _collect(self, conn, actor, org, identifiers):
        if not identifiers or len(identifiers) > 100 or len(set(identifiers)) != len(identifiers):
            raise ValueError("Selecione de 1 a 100 resultados diferentes.")
        p = self.repo.p
        rows = conn.execute(f'''SELECT a.*,l.state,l.version AS lifecycle_version,j.batch_id,
                j.document->>'filename' AS filename,x.version AS context_version,c.name AS client_name
            FROM {p}canonical_analyses a JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
            JOIN {p}conversion_jobs j ON j.job_id=a.job_id AND j.result_analysis_id=a.analysis_id
            JOIN {p}conversion_batches b ON b.batch_id=j.batch_id
            LEFT JOIN {p}pro_conversion_contexts x ON x.job_id=a.job_id AND x.organization_id=a.organization_id
            LEFT JOIN {p}pro_clients c ON c.id=a.client_id AND c.organization_id=a.organization_id
            WHERE a.analysis_id=ANY(%s) AND a.organization_id=%s AND b.identity_id=%s
                AND l.intent='explicit' AND j.financial_intent='explicit'
                AND b.identity_type='user' AND j.identity->>'identity_id'=%s AND j.status='completed'
                AND j.pro_document_purged_at IS NULL
                AND x.client_id IS NOT DISTINCT FROM a.client_id
                AND LEAST(a.expires_at,j.expires_at,b.expires_at)>clock_timestamp()
            ORDER BY a.analysis_id FOR SHARE OF a,j,b''', (identifiers, org, actor, actor)).fetchall()
        if len(rows) != len(identifiers):
            raise AnalysisNotFoundError
        financial = conn.execute(f'''SELECT m.id,m.version,a.version AS analysis_version,m.account_id,
                m.movement_date,m.analysis_id FROM {p}bank_movements m
            JOIN {p}canonical_analyses a ON a.analysis_id=m.analysis_id
            JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
            WHERE m.organization_id=%s AND l.intent='explicit' AND l.state='accepted' AND NOT m.is_deleted
                AND a.expires_at>clock_timestamp() ORDER BY m.id''', (org,)).fetchall()
        candidates = []
        for row in rows:
            movements = self.repo._movements(conn, row["analysis_id"])
            members = [{"id": str(m["id"]), "version": m["version"], "account_id": m["account_id"],
                        "date": m["movement_date"].isoformat(), "amount": str(m["amount"]),
                        "description": m["description"], "source": m["provenance"]}
                       for m in movements if not m["is_deleted"]]
            candidate = {"analysis_id": row["analysis_id"], "job_id": row["job_id"], "batch_id": row["batch_id"],
                         "filename": row["filename"], "version": row["version"], "state": row["state"],
                         "lifecycle_version": row["lifecycle_version"], "context_version": row["context_version"],
                         "client_id": row["client_id"], "client_name": row["client_name"], "currency": row["currency"],
                         "reviewed": bool(row["metadata"].get("reviewed_at")), "movements": members,
                         "expires_at": row["expires_at"].isoformat(),
                         "excluded": [{"id": str(m["id"]), "reason": "removed_in_review"} for m in movements if m["is_deleted"]],
                         "warnings": sorted({str(w) for m in movements for w in m["attributes"].get("warning_types", [])}),
                         "opening_balance": row["metadata"].get("opening_balance"),
                         "closing_balance": row["metadata"].get("closing_balance"), "coverage": "unconfirmed"}
            candidate["accounts"] = conn.execute(f'''SELECT id,name,bank_code,branch,account_number FROM {p}pro_accounts
                WHERE organization_id=%s AND client_id=%s AND id=ANY(%s) ORDER BY id''',
                (org, row["client_id"], sorted({m["account_id"] for m in members if m["account_id"]}))).fetchall()
            candidate["movement_period"] = {"start": min((m["date"] for m in members), default=None),
                                            "end": max((m["date"] for m in members), default=None)}
            candidate["net_amount"] = str(sum((Decimal(m["amount"]) for m in members), Decimal("0.00")))
            candidate["ambiguous"] = bool(set(candidate["warnings"]) & {
                "unreadable_date", "unreadable_amount", "ambiguous_sign", "ambiguous_account"})
            candidates.append(candidate)
        for candidate in candidates:
            for account in {m["account_id"] for m in candidate["movements"] if m["account_id"]}:
                dates = [m["date"] for m in candidate["movements"] if m["account_id"] == account]
                others = defaultdict(list)
                for movement in financial:
                    if movement["account_id"] == account and movement["analysis_id"] != candidate["analysis_id"]:
                        others[movement["analysis_id"]].append(movement["movement_date"].isoformat())
                for other in candidates:
                    if other is not candidate:
                        others[other["analysis_id"]].extend(m["date"] for m in other["movements"] if m["account_id"] == account)
                if any(period and min(dates) <= max(period) and min(period) <= max(dates) for period in others.values()):
                    candidate["overlap"] = True
            candidate["blockers"] = acceptance_blockers(candidate)
        revision = [{**m, "id": str(m["id"]), "movement_date": m["movement_date"].isoformat()} for m in financial]
        return candidates, acceptance_fingerprint(candidates, revision)

    def preview(self, actor, identifiers):
        with self.repo._connect() as conn:
            org = self._owner(conn, actor)
            candidates, fingerprint = self._collect(conn, actor, org, identifiers)
            if len({c["client_id"] for c in candidates}) != 1:
                raise ValueError("Confirme extratos de uma empresa por vez. Corrija a empresa antes de continuar.")
            now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
            expires = min(now + timedelta(minutes=15), *(datetime.fromisoformat(c["expires_at"]) for c in candidates))
            token = uuid4().hex
            payload = {"token": token, "documents": candidates, "expires_at": expires.isoformat(),
                       "can_confirm": not any(c["blockers"] for c in candidates)}
            conn.execute(f'''INSERT INTO {self.repo.p}financial_acceptance_previews
                (token,organization_id,actor_id,request_hash,payload,expires_at) VALUES(%s,%s,%s,%s,%s,%s)''',
                (token, org, actor, fingerprint, Jsonb(payload), expires))
            return payload

    def identify(self, actor, analysis_id, *, client_id=None, accounts, expected_version,
                 expected_context_version, operation_id, new_client=None, new_accounts=None):
        """One versioned destination command; original provenance is never rewritten."""
        if not operation_id or len(operation_id) > 128:
            raise ValueError("Identificador da correção inválido.")
        intent = {"command": "destination", "client": client_id, "accounts": accounts,
                  "version": expected_version, "context": expected_context_version}
        if new_client is not None:
            intent["new_client"] = new_client
        if new_accounts:
            intent["new_accounts"] = new_accounts
        request_hash = sha256(json.dumps(intent, sort_keys=True).encode()).hexdigest()
        repo, p = self.repo, self.repo.p
        with repo._connect() as conn:
            org = self._owner(conn, actor)
            row = conn.execute(f"SELECT * FROM {p}canonical_analyses WHERE analysis_id=%s AND organization_id=%s",
                               (analysis_id, org)).fetchone()
            if not row:
                raise AnalysisNotFoundError
            scope = MovementScope(actor, org, row["job_id"], analysis_id, row["client_id"])
            analysis, source = repo._analysis(conn, scope)
            receipt = conn.execute(f"SELECT * FROM {p}movement_operations WHERE analysis_id=%s AND operation_id=%s",
                                   (analysis_id, operation_id)).fetchone()
            if receipt:
                if receipt["actor_id"] != actor or receipt["request_hash"] != request_hash:
                    raise AnalysisEditConflictError
                repo._unexpired(conn, scope)
                return receipt["response"]
            lifecycle = conn.execute(f"SELECT state,intent FROM {p}canonical_analysis_lifecycle WHERE analysis_id=%s",
                                     (analysis_id,)).fetchone()
            context = conn.execute(f"SELECT * FROM {p}pro_conversion_contexts WHERE job_id=%s", (scope.job_id,)).fetchone()
            if (not lifecycle or lifecycle["intent"] != "explicit" or lifecycle["state"] not in {"prepared", "candidate"}
                    or analysis["version"] != expected_version
                    or (context["version"] if context else 0) != expected_context_version):
                raise AnalysisEditConflictError
            movements = repo._movements(conn, analysis_id)
            if set(accounts) != {str(m["id"]) for m in movements if not m["is_deleted"]}:
                raise ValueError("Identifique a conta de cada movimentação antes de salvar.")
            if new_accounts and set(new_accounts) - set(accounts.values()):
                raise ValueError("Selecione a conta nova nos movimentos que ela deve receber.")
            conn.execute(f'SET LOCAL search_path TO "{repo.schema}", public')
            identities = ReceivedStatements(_PostgresTransactionDb())
            evidence = identities.document_source(conn, org, scope.job_id)
            try:
                client_id = identities.document_client(conn, actor, evidence, client_id=client_id, new_client=new_client)
            except KeyError:
                raise AnalysisNotFoundError from None
            if not client_id:
                raise ValueError("Escolha o cliente antes de salvar a identificação.")
            created_accounts = {key: identities.document_account(conn, org, actor, client_id, draft)
                                for key, draft in (new_accounts or {}).items()}
            accounts = {movement: created_accounts.get(account, account) for movement, account in accounts.items()}
            valid_accounts = conn.execute(f"SELECT id FROM {p}pro_accounts WHERE client_id=%s AND organization_id=%s FOR SHARE",
                                          (client_id, org)).fetchall()
            if set(accounts.values()) - {a["id"] for a in valid_accounts}:
                raise AnalysisNotFoundError
            now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"].isoformat()
            metadata = {**analysis["metadata"], "updated_at": now}
            metadata.pop("reviewed_at", None)
            for movement in movements:
                account = accounts.get(str(movement["id"]))
                changed = conn.execute(f'''UPDATE {p}bank_movements SET client_id=%s,account_id=%s,
                    version=version+1,review_state='pending' WHERE id=%s RETURNING version''',
                    (client_id, account, movement["id"])).fetchone()
                conn.execute(f'''INSERT INTO {p}movement_revisions
                    (analysis_id,movement_id,version,operation_id,actor_id,channel,before_value,after_value)
                    VALUES(%s,%s,%s,%s,%s,'central',%s,%s)''', (analysis_id, movement["id"], changed["version"],
                    operation_id, actor, Jsonb({"client_id": movement["client_id"], "account_id": movement["account_id"],
                                               "review_state": movement["review_state"]}),
                    Jsonb({"client_id": client_id, "account_id": account, "review_state": "pending"})))
            account_ids = set(accounts.values())
            single_account = next(iter(account_ids)) if len(account_ids) == 1 else None
            response = {"analysis_id": analysis_id, "client_id": client_id, "version": analysis["version"]+1,
                        "context_version": expected_context_version+1, "operation_id": operation_id}
            conn.execute(f'''INSERT INTO {p}movement_operations
                (analysis_id,operation_id,request_hash,actor_id,channel,version,response,metadata_change)
                VALUES(%s,%s,%s,%s,'central',%s,%s,%s)''', (analysis_id, operation_id, request_hash, actor,
                response["version"], Jsonb(response), Jsonb({"command": "destination", "context_version": expected_context_version+1,
                    "before": {"client_id": scope.client_id}, "after": {"client_id": client_id}})))
            conn.execute("SELECT set_config('ofx.destination_operation',%s,true)", (operation_id,))
            updated = conn.execute(f'''UPDATE {p}canonical_analyses SET client_id=%s,metadata=%s,version=version+1
                WHERE analysis_id=%s RETURNING *''', (client_id, Jsonb(metadata), analysis_id)).fetchone()
            conn.execute(f'''INSERT INTO {p}pro_conversion_contexts
                (job_id,organization_id,client_id,account_id,version,created_by,updated_by,created_at,updated_at)
                VALUES(%s,%s,%s,%s,1,%s,%s,%s,%s)
                ON CONFLICT(organization_id,job_id) DO UPDATE SET client_id=EXCLUDED.client_id,account_id=EXCLUDED.account_id,
                    updated_by=EXCLUDED.updated_by,updated_at=EXCLUDED.updated_at,
                    version=pro_conversion_contexts.version+1''', (scope.job_id, org, client_id, single_account, actor, actor, now, now))
            corrected = replace(scope, client_id=client_id)
            repo._project(conn, corrected, repo._snapshot(conn, updated), source)
            repo._unexpired(conn, corrected)
            return response

    def confirm(self, actor, token, operation_id):
        if not operation_id or len(operation_id) > 128:
            raise ValueError("Identificador da confirmação inválido.")
        p = self.repo.p
        with self.repo._connect() as conn:
            org = self._owner(conn, actor)
            receipt = conn.execute(f'''SELECT * FROM {p}financial_acceptance_operations
                WHERE organization_id=%s AND operation_id=%s''', (org, operation_id)).fetchone()
            if receipt:
                if receipt["actor_id"] != actor or receipt["request_hash"] != token:
                    raise AnalysisEditConflictError
                self._collect(conn, actor, org, receipt["response"]["analysis_ids"])
                return receipt["response"]
            preview = conn.execute(f'''SELECT * FROM {p}financial_acceptance_previews
                WHERE token=%s AND organization_id=%s AND actor_id=%s AND expires_at>clock_timestamp()''',
                (token, org, actor)).fetchone()
            if not preview:
                raise AnalysisEditConflictError
            identifiers = [c["analysis_id"] for c in preview["payload"]["documents"]]
            candidates, fingerprint = self._collect(conn, actor, org, identifiers)
            if fingerprint != preview["request_hash"] or any(c["blockers"] for c in candidates):
                raise AnalysisEditConflictError
            now = conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
            if now >= preview["expires_at"]:
                raise AnalysisEditConflictError
            CanonicalProService(self.repo, None).assert_entitled(conn, actor)
            response = {"operation_id": operation_id, "actor_id": actor, "accepted_at": now.isoformat(),
                        "analysis_ids": identifiers, "documents": candidates,
                        "accepted_count": sum(len(c["movements"]) for c in candidates)}
            conn.execute(f'''INSERT INTO {p}financial_acceptance_operations
                (organization_id,operation_id,actor_id,request_hash,response) VALUES(%s,%s,%s,%s,%s)''',
                (org, operation_id, actor, token, Jsonb(response)))
            for candidate in candidates:
                for movement in candidate["movements"]:
                    conn.execute(f'''INSERT INTO {p}financial_acceptance_members
                        (organization_id,analysis_id,movement_id,operation_id,accepted_version,movement_version)
                        VALUES(%s,%s,%s,%s,%s,%s)''',
                        (org, candidate["analysis_id"], movement["id"], operation_id, candidate["version"], movement["version"]))
                conn.execute(f'''UPDATE {p}canonical_analysis_lifecycle SET state='accepted',version=version+1,
                    accepted_version=%s WHERE analysis_id=%s''', (candidate["version"], candidate["analysis_id"]))
                conn.execute(f'''UPDATE {p}canonical_analyses SET read_enabled=TRUE,edit_enabled=TRUE,ui_enabled=TRUE
                    WHERE analysis_id=%s''', (candidate["analysis_id"],))
            return response

    def receipt(self, actor, operation_id):
        with self.repo._connect() as conn:
            org = self._owner(conn, actor, write=False)
            row = conn.execute(f'''SELECT response FROM {self.repo.p}financial_acceptance_operations
                WHERE organization_id=%s AND operation_id=%s AND actor_id=%s''', (org, operation_id, actor)).fetchone()
            if not row:
                raise AnalysisNotFoundError
            self._collect(conn, actor, org, row["response"]["analysis_ids"])
            return row["response"]
