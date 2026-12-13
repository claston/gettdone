"""Global work queue over owned source jobs; no duplicate document store."""
from app.application.canonical_pro import CanonicalProService
from app.application.errors import AnalysisNotFoundError
from app.application.financial_incorporations import FinancialIncorporations


class DocumentDeletionBlocked(Exception):
    """The selected import cannot be deleted in its current state."""


class DocumentWork:
    def __init__(self, repository):
        self.repo = repository

    def _delete_blocker_sql(self):
        # Both callers join the lifecycle for the same job and scope the organization.
        return f"""CASE
            WHEN l.state IN ('accepted','legacy_accepted') THEN 'sent'
            WHEN EXISTS (
                SELECT 1 FROM {self.repo.p}pro_document_movement_links dl
                WHERE dl.job_id=j.job_id AND dl.organization_id=o.id
                    AND dl.state='confirmed' AND dl.expires_at::timestamptz>clock_timestamp()
            ) THEN 'linked'
            WHEN j.status NOT IN ('completed','failed') THEN 'processing'
        END"""

    def delete(self, actor, job_id, *, expected_version):
        p = self.repo.p
        with self.repo._connect() as conn:
            conn.execute("SET LOCAL lock_timeout = '5s'")
            org = FinancialIncorporations(self.repo)._owner(conn, actor)
            # The organization lock also guards incorporation and link commands.
            # Read the version after acquiring the job lock shared with review edits.
            owned = conn.execute(f"""SELECT j.job_id FROM {p}conversion_jobs j
                JOIN {p}conversion_batches b ON b.batch_id=j.batch_id
                WHERE j.job_id=%s AND b.identity_type='user' AND b.identity_id=%s
                    AND j.identity->>'identity_type'='user' AND j.identity->>'identity_id'=%s
                    AND j.product='pro' AND j.financial_intent='explicit' FOR UPDATE OF j
            """, (job_id, actor, actor)).fetchone()
            if owned is None:
                raise AnalysisNotFoundError
            row = conn.execute(f"""SELECT j.document_deleted_at, j.result_analysis_id,
                    LEAST(j.expires_at,b.expires_at,a.expires_at)>clock_timestamp()
                        AND j.pro_document_purged_at IS NULL AS available,
                    a.version, {self._delete_blocker_sql()} AS delete_blocker
                FROM {p}conversion_jobs j JOIN {p}conversion_batches b ON b.batch_id=j.batch_id
                JOIN {p}pro_organizations o ON o.owner_user_id=b.identity_id
                LEFT JOIN {p}canonical_analyses a ON a.job_id=j.job_id AND a.organization_id=o.id
                LEFT JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
                WHERE j.job_id=%s AND o.id=%s
            """, (job_id, org)).fetchone()
            if row['document_deleted_at'] is not None:
                return
            if not row['available']:
                raise AnalysisNotFoundError
            if row['delete_blocker']:
                raise DocumentDeletionBlocked(row['delete_blocker'])
            if row['version'] != expected_version:
                raise DocumentDeletionBlocked('updated')

            # Updating expires_at also invokes existing batch/metadata propagation.
            conn.execute(f"""UPDATE {p}conversion_jobs SET document_deleted_at=clock_timestamp(),
                expires_at=clock_timestamp(),updated_at=clock_timestamp() WHERE job_id=%s""", (job_id,))
            if row['result_analysis_id']:
                conn.execute(f"""DELETE FROM {p}financial_acceptance_previews
                    WHERE organization_id=%s AND payload->'documents'
                        @> jsonb_build_array(jsonb_build_object('analysis_id',%s::text))""",
                    (org, row['result_analysis_id']))

    def deletion_blocker(self, conn, job_id):
        p = self.repo.p
        row = conn.execute(f"""SELECT {self._delete_blocker_sql()} AS delete_blocker
            FROM {p}conversion_jobs j JOIN {p}conversion_batches b ON b.batch_id=j.batch_id
            JOIN {p}pro_organizations o ON o.owner_user_id=b.identity_id
            LEFT JOIN {p}canonical_analyses a ON a.job_id=j.job_id AND a.organization_id=o.id
            LEFT JOIN {p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
            WHERE j.job_id=%s""", (job_id,)).fetchone()
        if row is None:
            raise AnalysisNotFoundError
        return row['delete_blocker']

    def list(self, actor, *, search='', client='', status='all', offset=0, limit=50):
        repo = self.repo
        with repo._connect() as conn:
            conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            conn.execute("SET LOCAL statement_timeout = '10s'")
            CanonicalProService(repo, None).assert_entitled(conn, actor, read_only=True)
            params = dict(actor=actor, search=search, client=client, status=status, offset=offset, limit=limit)
            cte = f'''WITH documents AS (
                SELECT j.job_id,j.batch_id,j.document->>'filename' AS filename,j.status,
                    j.created_at,LEAST(j.expires_at,b.expires_at,a.expires_at) AS expires_at,
                    COALESCE(a.analysis_id,CASE WHEN j.result_payload->'analysis'->'financial_document' IS NOT NULL
                        AND j.result_payload->'analysis'->'financial_document'<>'null'::jsonb THEN j.result_analysis_id END) AS analysis_id,
                    a.version,COALESCE(a.client_id,x.client_id) AS client_id,c.name AS client_name,l.state AS lifecycle,
                    {self._delete_blocker_sql()} AS delete_blocker,
                    CASE WHEN j.status='failed' THEN CASE
                        WHEN j.failure_code IN ('MaxPagesPerFileExceededError','pages_limit_exceeded','ocr_pages_limit_exceeded')
                            THEN 'file_page_limit'
                        WHEN j.failure_code IN ('monthly_pages_quota_exceeded','pro_monthly_pages_quota_exceeded','ConversionProQuotaError')
                            OR (j.failure_code IN ('QuotaExceededError','quota_exceeded') AND j.identity->>'quota_mode'='pages')
                            THEN 'page_quota'
                        WHEN j.failure_code IN ('QuotaExceededError','quota_exceeded','weekly_quota_exceeded')
                            THEN 'conversion_quota'
                    END END AS failure_reason,
                    (a.analysis_id IS NOT NULL AND COALESCE(a.metadata->'financial_document','null'::jsonb)='null'::jsonb) AS can_send,
                    CASE WHEN a.metadata->>'file_type'='pdf'
                        AND COALESCE(a.metadata->'financial_document','null'::jsonb)='null'::jsonb
                        AND l.state IN ('prepared','candidate') THEN CASE
                            WHEN a.metadata->'statement_balance_check'->>'difference' IS NOT NULL
                                OR a.metadata#>>'{{pdf_processing_metrics,balance_validation_status}}'='review_required'
                                THEN 'review_required'
                            WHEN COALESCE(a.metadata#>>'{{pdf_processing_metrics,financial_controls_validated}}','0')<>'1'
                                THEN 'unverified' END
                    END AS balance_status,
                    CASE WHEN l.state IN ('accepted','legacy_accepted') THEN 'sent'
                        WHEN j.status<>'completed' THEN 'processing'
                        WHEN a.analysis_id IS NULL THEN CASE
                            WHEN COALESCE(j.result_payload->'analysis'->'financial_document','null'::jsonb)='null'::jsonb THEN 'unsupported'
                            WHEN x.client_id IS NULL THEN 'identity'
                            WHEN j.result_payload->>'reviewed_at' IS NOT NULL
                                AND j.result_payload->>'reviewed_at'>=COALESCE(j.result_payload->'analysis'->>'updated_at','')
                                AND j.result_payload->>'reviewed_at'>=COALESCE(x.updated_at,'') THEN 'reviewed'
                            ELSE 'pending' END
                        WHEN a.client_id IS NULL OR EXISTS(SELECT 1 FROM {repo.p}bank_movements m
                            WHERE m.analysis_id=a.analysis_id AND NOT m.is_deleted AND m.account_id IS NULL) THEN 'identity'
                        WHEN a.metadata->>'reviewed_at' IS NOT NULL THEN 'reviewed'
                        ELSE 'pending' END AS work_status
                FROM {repo.p}conversion_jobs j
                JOIN {repo.p}conversion_batches b ON b.batch_id=j.batch_id
                JOIN {repo.p}pro_organizations o ON o.owner_user_id=b.identity_id
                JOIN {repo.p}users u ON u.id=o.owner_user_id AND u.is_active
                LEFT JOIN {repo.p}canonical_analyses a ON a.analysis_id=j.result_analysis_id
                    AND a.job_id=j.job_id AND a.organization_id=o.id
                LEFT JOIN {repo.p}canonical_analysis_lifecycle l ON l.analysis_id=a.analysis_id
                LEFT JOIN {repo.p}pro_conversion_contexts x ON x.job_id=j.job_id AND x.organization_id=o.id
                LEFT JOIN {repo.p}pro_clients c ON c.id=COALESCE(a.client_id,x.client_id) AND c.organization_id=o.id
                WHERE b.identity_type='user' AND b.identity_id=%(actor)s
                    AND j.identity->>'identity_type'='user' AND j.identity->>'identity_id'=%(actor)s
                    AND j.financial_intent='explicit' AND j.pro_document_purged_at IS NULL
                    AND LEAST(j.expires_at,b.expires_at,a.expires_at)>clock_timestamp()
            ), filtered AS (SELECT * FROM documents WHERE
                (%(client)s='' OR client_id=%(client)s)
                AND (%(search)s='' OR strpos(lower(filename || ' ' || COALESCE(client_name,'')),lower(%(search)s))>0))'''
            counts = conn.execute(cte + ' SELECT work_status,count(*) AS count FROM filtered GROUP BY work_status', params).fetchall()
            rows = conn.execute(cte + ''' SELECT * FROM filtered WHERE
                %(status)s='all' OR work_status=%(status)s OR
                (%(status)s='pending' AND work_status IN ('identity','pending','processing','unsupported'))
                ORDER BY created_at DESC,job_id DESC LIMIT %(limit)s OFFSET %(offset)s''', params).fetchall()
            totals = {row['work_status']: row['count'] for row in counts}
            totals['all'] = sum(totals.values())
            totals['pending'] = sum(totals.get(key, 0) for key in ('pending','identity','processing','unsupported'))
            return {'items': rows, 'counts': totals, 'total': totals.get(status, 0),
                    'next_offset': offset+limit if offset+limit < totals.get(status, 0) else None}
