-- Uma linha por período de plano; preserva planos encerrados e versões antigas.
-- Preço de tabela e liberação não são receita nem confirmação de pagamento.
SELECT COUNT(*) OVER () AS linhas_resultado_total,
    MD5('registered:' || u.id) AS usuario_ref, MD5('subscription:' || s.id) AS assinatura_ref,
    s.status AS status_atual, p.code AS plano, p.version AS versao_plano,
    p.price_cents AS preco_tabela_centavos, p.currency, p.billing_period,
    p.quota_mode, p.quota_limit, p.quota_window_days,
    p.max_pages_per_file, p.max_pages_per_file_ocr,
    s.started_at::timestamptz AT TIME ZONE 'UTC' AS inicio_em_utc,
    NULLIF(s.ended_at, '')::timestamptz AT TIME ZONE 'UTC' AS fim_em_utc,
    s.status <> 'active' AND NULLIF(s.ended_at, '') IS NULL AS fim_historico_desconhecido,
    EXISTS (SELECT 1 FROM gettdone.checkout_intents c WHERE c.user_id = s.user_id
        AND c.plan_code = p.code AND c.status = 'RELEASED_FOR_USE'
        AND NULLIF(c.released_at, '')::timestamptz = s.started_at::timestamptz) AS pedido_liberado_mesmo_instante
FROM gettdone.user_plan_subscriptions s JOIN gettdone.plan_versions p ON p.id = s.plan_version_id
JOIN gettdone.users u ON u.id = s.user_id
WHERE NOT u.is_admin AND s.started_at::timestamptz < CURRENT_TIMESTAMP
ORDER BY s.started_at::timestamptz, assinatura_ref;
