-- Execute cada arquivo separadamente no Neon e exporte o resultado como CSV.
-- Somente SELECT. Preserva os offsets das datas ISO gravadas pela aplicação.
-- Cobertura de toda a base, inclusive administradores; não é um funil.
WITH fontes AS (
    SELECT 'users' AS fonte, created_at FROM gettdone.users
    UNION ALL SELECT 'user_conversions', created_at FROM gettdone.user_conversions
    UNION ALL SELECT 'anonymous_conversion_events', created_at FROM gettdone.anonymous_conversion_events
    UNION ALL SELECT 'product_events', created_at FROM gettdone.product_events
    UNION ALL SELECT 'user_login_events', created_at FROM gettdone.user_login_events
    UNION ALL SELECT 'checkout_intents', created_at FROM gettdone.checkout_intents
    UNION ALL SELECT 'checkout_intent_events', created_at FROM gettdone.checkout_intent_events
    UNION ALL SELECT 'user_plan_subscriptions', started_at FROM gettdone.user_plan_subscriptions
), datas AS (
    SELECT fonte, NULLIF(created_at, '')::timestamptz AS instante FROM fontes
), nomes(fonte) AS (
    VALUES ('users'), ('user_conversions'), ('anonymous_conversion_events'),
        ('product_events'), ('user_login_events'), ('checkout_intents'),
        ('checkout_intent_events'), ('user_plan_subscriptions')
)
SELECT COUNT(*) OVER () AS linhas_resultado_total, n.fonte, 'gettdone'::text AS schema_consultado,
    CURRENT_TIMESTAMP AT TIME ZONE 'UTC' AS extraido_em_utc,
    COUNT(d.fonte) AS registros,
    MIN(d.instante) AT TIME ZONE 'UTC' AS primeiro_registro_utc,
    MAX(d.instante) AT TIME ZONE 'UTC' AS ultimo_registro_utc,
    COUNT(*) FILTER (WHERE d.instante >= CURRENT_TIMESTAMP - INTERVAL '30 days'
        AND d.instante < CURRENT_TIMESTAMP) AS registros_ultimos_30_dias,
    COUNT(*) FILTER (WHERE d.fonte IS NOT NULL AND d.instante IS NULL) AS datas_ausentes,
    COUNT(*) FILTER (WHERE d.instante >= CURRENT_TIMESTAMP) AS registros_futuros
FROM nomes n LEFT JOIN datas d USING (fonte)
GROUP BY n.fonte ORDER BY n.fonte;
