"""Remove transient previews and expired receipts using the existing retention authority."""
def cleanup_financial_preparation(repo):
    with repo._connect() as conn:
        previews = conn.execute(f'''DELETE FROM {repo.p}financial_acceptance_previews
            WHERE token IN (SELECT token FROM {repo.p}financial_acceptance_previews
                WHERE expires_at<=clock_timestamp() ORDER BY expires_at LIMIT 1000)
            RETURNING token''').fetchall()
        # Receipt payloads contain personal financial data. Keep them during the
        # paid retention window, then remove only after canonical members expired.
        receipts = conn.execute(f'''DELETE FROM {repo.p}financial_acceptance_operations op
            USING {repo.p}pro_organizations o,{repo.p}pro_document_retention_accounts r
            WHERE o.id=op.organization_id AND r.owner_id=o.owner_user_id
                AND r.delete_after<=clock_timestamp()
                AND NOT EXISTS (SELECT 1 FROM {repo.p}financial_acceptance_members m
                    WHERE m.organization_id=op.organization_id AND m.operation_id=op.operation_id)
            RETURNING operation_id''').fetchall()
        return {'expired_previews_removed':len(previews),'expired_receipts_removed':len(receipts)}
