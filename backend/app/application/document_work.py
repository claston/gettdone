"""Global work queue over owned source jobs; no duplicate document store."""
from app.application.canonical_pro import CanonicalProService


class DocumentWork:
    def __init__(self, repository):
        self.repo = repository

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
                    (a.analysis_id IS NOT NULL AND COALESCE(a.metadata->'financial_document','null'::jsonb)='null'::jsonb) AS can_send,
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
