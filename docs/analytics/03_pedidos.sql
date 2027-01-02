-- Uma linha por pedido. Associação por e-mail só quando user_id está ausente
-- e há exatamente um cadastro com esse e-mail normalizado. Não exporta o e-mail.
WITH emails AS (
    SELECT LOWER(TRIM(email)) AS email_normalizado, MIN(id) AS user_id
    FROM gettdone.users WHERE NULLIF(TRIM(email), '') IS NOT NULL GROUP BY LOWER(TRIM(email)) HAVING COUNT(*) = 1
), pedidos AS (
    SELECT c.*, COALESCE(NULLIF(c.user_id, ''), e.user_id) AS usuario_associado,
        CASE WHEN NULLIF(c.user_id, '') IS NOT NULL THEN 'user_id'
            WHEN e.user_id IS NOT NULL THEN 'email_unico_inferido'
            ELSE 'sem_associacao' END AS origem_associacao
    FROM gettdone.checkout_intents c LEFT JOIN emails e
        ON NULLIF(c.user_id, '') IS NULL AND LOWER(TRIM(c.customer_email)) = e.email_normalizado
    WHERE c.created_at::timestamptz < CURRENT_TIMESTAMP
), eventos AS (
    SELECT intent_id, MIN(created_at::timestamptz) FILTER (WHERE event_type = 'PAYMENT_LINK_SENT') AS primeiro_link_em,
        MIN(created_at::timestamptz) FILTER (WHERE event_type = 'PLAN_RELEASED') AS primeira_liberacao_evento_em
    FROM gettdone.checkout_intent_events WHERE created_at::timestamptz < CURRENT_TIMESTAMP GROUP BY intent_id
)
SELECT COUNT(*) OVER () AS linhas_resultado_total, MD5('checkout:' || c.id) AS pedido_ref,
    MD5('registered:' || u.id) AS usuario_ref,
    c.origem_associacao, c.usuario_associado IS NOT NULL AND u.id IS NULL AS usuario_associado_ausente,
    c.status AS status_atual, c.plan_code, c.price_cents AS preco_pedido_centavos, c.currency, c.billing_period,
    c.created_at::timestamptz AT TIME ZONE 'UTC' AS pedido_em_utc,
    u.created_at::timestamptz AT TIME ZONE 'UTC' AS cadastro_em_utc,
    ROUND(EXTRACT(EPOCH FROM (c.created_at::timestamptz - u.created_at::timestamptz)) / 86400, 2) AS dias_cadastro_ate_pedido,
    COALESCE(e.primeiro_link_em, NULLIF(c.payment_link_sent_at, '')::timestamptz) AT TIME ZONE 'UTC' AS primeiro_link_pagamento_em_utc,
    NULLIF(c.payment_link_sent_at, '')::timestamptz AT TIME ZONE 'UTC' AS ultimo_link_snapshot_em_utc,
    NULLIF(c.released_at, '')::timestamptz AT TIME ZONE 'UTC' AS liberado_em_utc,
    e.primeira_liberacao_evento_em AT TIME ZONE 'UTC' AS primeira_liberacao_evento_em_utc,
    ROUND(EXTRACT(EPOCH FROM (COALESCE(e.primeiro_link_em, NULLIF(c.payment_link_sent_at, '')::timestamptz)
        - c.created_at::timestamptz)) / 3600, 2) AS horas_pedido_ate_primeiro_link,
    ROUND(EXTRACT(EPOCH FROM (NULLIF(c.released_at, '')::timestamptz - c.created_at::timestamptz)) / 3600, 2) AS horas_pedido_ate_liberacao,
    CASE WHEN c.status IN ('REQUESTED', 'AWAITING_PAYMENT', 'pending')
        THEN ROUND(EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - c.created_at::timestamptz)) / 86400, 2) END AS dias_pedido_aberto,
    h.tentativas_antes_pedido, h.sucessos_antes_pedido, h.dias_sucesso_antes_pedido,
    h.bloqueios_cota_7d_antes_pedido,
    CASE WHEN u.id IS NOT NULL THEN EXISTS (SELECT 1 FROM gettdone.user_plan_subscriptions s JOIN gettdone.plan_versions p ON p.id = s.plan_version_id
        WHERE s.user_id = u.id AND p.price_cents > 0 AND s.started_at::timestamptz < c.created_at::timestamptz) END AS teve_plano_comercial_antes_pedido
FROM pedidos c LEFT JOIN gettdone.users u ON u.id = c.usuario_associado
LEFT JOIN eventos e ON e.intent_id = c.id
LEFT JOIN LATERAL (
    SELECT COUNT(*) AS tentativas_antes_pedido,
        COUNT(*) FILTER (WHERE LOWER(TRIM(v.status)) IN ('sucesso', 'success', 'completed')) AS sucessos_antes_pedido,
        COUNT(DISTINCT (v.created_at::timestamptz AT TIME ZONE 'America/Sao_Paulo')::date)
            FILTER (WHERE LOWER(TRIM(v.status)) IN ('sucesso', 'success', 'completed')) AS dias_sucesso_antes_pedido,
        COUNT(*) FILTER (WHERE v.created_at::timestamptz >= c.created_at::timestamptz - INTERVAL '7 days'
            AND v.error_code IN ('quota_exceeded', 'weekly_quota_exceeded', 'monthly_pages_quota_exceeded',
                'pro_monthly_pages_quota_exceeded')) AS bloqueios_cota_7d_antes_pedido
    FROM gettdone.user_conversions v WHERE v.user_id = u.id AND v.created_at::timestamptz < c.created_at::timestamptz
) h ON u.id IS NOT NULL
WHERE NOT COALESCE(u.is_admin, FALSE)
ORDER BY c.created_at::timestamptz, pedido_ref;
