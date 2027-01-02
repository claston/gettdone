-- Uma linha por cadastro não administrador, inclusive sem uso e desativado.
-- "Plano comercial" significa preço de tabela > 0; não confirma pagamento.
WITH parametros AS (
    SELECT CURRENT_TIMESTAMP AS corte
), planos AS (
    SELECT s.user_id, s.started_at::timestamptz AS inicio,
        NULLIF(s.ended_at, '')::timestamptz AS fim, s.status,
        p.code, p.price_cents, p.quota_mode
    FROM gettdone.user_plan_subscriptions s JOIN gettdone.plan_versions p ON p.id = s.plan_version_id
    CROSS JOIN parametros x WHERE s.started_at::timestamptz < x.corte
), primeiro_plano AS (
    SELECT user_id, MIN(inicio) AS primeiro_plano_em
    FROM planos WHERE price_cents > 0 GROUP BY user_id
), plano_atual AS (
    SELECT DISTINCT ON (user_id) user_id, code, price_cents, quota_mode
    FROM planos CROSS JOIN parametros x WHERE status = 'active' AND (fim IS NULL OR fim > x.corte)
    ORDER BY user_id, inicio DESC, code
), conversoes AS (
    SELECT c.user_id, c.created_at::timestamptz AS instante,
        (c.created_at::timestamptz AT TIME ZONE 'America/Sao_Paulo')::date AS dia,
        LOWER(TRIM(c.status)) IN ('sucesso', 'success', 'completed') AS sucesso,
        LOWER(TRIM(c.status)) IN ('falha', 'failed', 'failure', 'error') AS falha,
        COALESCE(c.error_code IN ('quota_exceeded', 'weekly_quota_exceeded',
            'monthly_pages_quota_exceeded', 'pro_monthly_pages_quota_exceeded'), FALSE) AS bloqueio_cota
    FROM gettdone.user_conversions c CROSS JOIN parametros x
    WHERE c.created_at::timestamptz < x.corte
), uso AS (
    SELECT u.id AS user_id,
        MIN(c.instante) AS primeira_tentativa_em, MAX(c.instante) AS ultima_tentativa_em,
        MIN(c.instante) FILTER (WHERE c.sucesso) AS primeiro_sucesso_em,
        MAX(c.instante) FILTER (WHERE c.sucesso) AS ultimo_sucesso_em,
        COUNT(c.instante) AS tentativas_total,
        COUNT(*) FILTER (WHERE c.sucesso) AS sucessos_total,
        COUNT(*) FILTER (WHERE c.falha) AS falhas_total,
        COUNT(*) FILTER (WHERE c.bloqueio_cota) AS bloqueios_cota_total,
        COUNT(DISTINCT c.dia) FILTER (WHERE c.sucesso) AS dias_com_sucesso_total,
        COUNT(DISTINCT DATE_TRUNC('week', c.dia::timestamp)) FILTER (WHERE c.sucesso) AS semanas_com_sucesso_total,
        COUNT(*) FILTER (WHERE c.instante >= x.corte - INTERVAL '30 days') AS tentativas_30d,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante >= x.corte - INTERVAL '30 days') AS sucessos_30d,
        COUNT(DISTINCT c.dia) FILTER (WHERE c.sucesso AND c.instante >= x.corte - INTERVAL '30 days') AS dias_com_sucesso_30d,
        COUNT(*) FILTER (WHERE c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS tentativas_antes_primeiro_plano,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS sucessos_antes_primeiro_plano,
        COUNT(DISTINCT c.dia) FILTER (WHERE c.sucesso AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS dias_sucesso_antes_primeiro_plano,
        COUNT(DISTINCT DATE_TRUNC('week', c.dia::timestamp)) FILTER
            (WHERE c.sucesso AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS semanas_sucesso_antes_primeiro_plano,
        MIN(c.instante) FILTER (WHERE c.sucesso AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS primeiro_sucesso_pre_plano,
        MAX(c.instante) FILTER (WHERE c.sucesso AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS ultimo_sucesso_pre_plano,
        COUNT(*) FILTER (WHERE c.bloqueio_cota AND c.instante < COALESCE(p.primeiro_plano_em, x.corte)) AS bloqueios_cota_antes_primeiro_plano,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante >= p.primeiro_plano_em
            AND c.instante < p.primeiro_plano_em + INTERVAL '30 days') AS sucessos_30d_apos_primeiro_plano,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante >= u.created_at::timestamptz
            AND c.instante < u.created_at::timestamptz + INTERVAL '7 days') AS sucessos_primeiros_7d,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante >= u.created_at::timestamptz + INTERVAL '7 days'
            AND c.instante < u.created_at::timestamptz + INTERVAL '14 days') AS sucessos_dias_7_a_13,
        COUNT(*) FILTER (WHERE c.sucesso AND c.instante >= u.created_at::timestamptz + INTERVAL '28 days'
            AND c.instante < u.created_at::timestamptz + INTERVAL '35 days') AS sucessos_dias_28_a_34
    FROM gettdone.users u CROSS JOIN parametros x
    LEFT JOIN primeiro_plano p ON p.user_id = u.id
    LEFT JOIN conversoes c ON c.user_id = u.id
    WHERE NOT u.is_admin AND u.created_at::timestamptz < x.corte
    GROUP BY u.id, p.primeiro_plano_em, x.corte
), eventos AS (
    SELECT e.identity_id AS user_id, MAX(e.created_at::timestamptz) AS ultimo_evento_em,
        MIN(e.created_at::timestamptz) FILTER (WHERE e.event_type = 'download') AS primeiro_download_em,
        COUNT(*) FILTER (WHERE e.event_type = 'download') AS downloads_total,
        COUNT(*) FILTER (WHERE e.event_type = 'plans_view') AS visitas_planos_total,
        COUNT(*) FILTER (WHERE e.event_type = 'plan_cta_click') AS cliques_plano_total,
        COUNT(*) FILTER (WHERE e.event_type = 'checkout_view') AS visitas_checkout_total,
        COUNT(*) FILTER (WHERE e.event_type = 'download'
            AND e.created_at::timestamptz < COALESCE(p.primeiro_plano_em, x.corte)) AS downloads_antes_primeiro_plano
    FROM gettdone.product_events e CROSS JOIN parametros x
    LEFT JOIN primeiro_plano p ON p.user_id = e.identity_id
    WHERE e.identity_type = 'registered' AND e.created_at::timestamptz < x.corte
    GROUP BY e.identity_id
), logins AS (
    SELECT user_id, MAX(created_at::timestamptz) AS ultimo_login_em
    FROM gettdone.user_login_events CROSS JOIN parametros x
    WHERE created_at::timestamptz < x.corte GROUP BY user_id
)
SELECT COUNT(*) OVER () AS linhas_resultado_total, MD5('registered:' || u.id) AS usuario_ref,
    x.corte AT TIME ZONE 'UTC' AS extraido_em_utc,
    u.created_at::timestamptz AT TIME ZONE 'UTC' AS cadastro_em_utc,
    DATE_TRUNC('month', u.created_at::timestamptz AT TIME ZONE 'America/Sao_Paulo')::date AS mes_cadastro,
    u.is_active AS conta_habilitada, u.auth_provider,
    ROUND(EXTRACT(EPOCH FROM (x.corte - u.created_at::timestamptz)) / 86400, 2) AS idade_cadastro_dias,
    a.code AS plano_atual, a.price_cents AS preco_tabela_plano_atual_centavos,
    CASE WHEN a.price_cents > 0 THEN 'plano_comercial_ativo'
        WHEN p.primeiro_plano_em IS NOT NULL THEN 'ex_plano_comercial'
        ELSE 'nunca_teve_plano_comercial' END AS segmento_plano,
    p.primeiro_plano_em AT TIME ZONE 'UTC' AS primeiro_plano_comercial_em_utc,
    ROUND(EXTRACT(EPOCH FROM (p.primeiro_plano_em - u.created_at::timestamptz)) / 86400, 2) AS dias_cadastro_ate_plano,
    CASE WHEN p.primeiro_plano_em IS NULL THEN 'sem_plano_comercial'
        WHEN h.tentativas_antes_primeiro_plano = 0 THEN 'sem_tentativa_registrada_antes'
        WHEN h.sucessos_antes_primeiro_plano = 0 THEN 'tentou_sem_sucesso_antes'
        ELSE 'usou_com_sucesso_antes' END AS jornada_ate_plano,
    h.primeira_tentativa_em AT TIME ZONE 'UTC' AS primeira_tentativa_em_utc,
    h.ultima_tentativa_em AT TIME ZONE 'UTC' AS ultima_tentativa_em_utc,
    h.primeiro_sucesso_em AT TIME ZONE 'UTC' AS primeiro_sucesso_em_utc,
    h.ultimo_sucesso_em AT TIME ZONE 'UTC' AS ultimo_sucesso_em_utc,
    h.tentativas_total, h.sucessos_total, h.falhas_total, h.bloqueios_cota_total,
    h.dias_com_sucesso_total, h.semanas_com_sucesso_total,
    h.tentativas_30d, h.sucessos_30d, h.dias_com_sucesso_30d,
    h.tentativas_30d > 0 AS tentou_ultimos_30d, h.sucessos_30d > 0 AS ativo_produto_30d,
    h.tentativas_antes_primeiro_plano, h.sucessos_antes_primeiro_plano,
    h.dias_sucesso_antes_primeiro_plano, h.semanas_sucesso_antes_primeiro_plano,
    ROUND(EXTRACT(EPOCH FROM (h.ultimo_sucesso_pre_plano - h.primeiro_sucesso_pre_plano)) / 86400, 2) AS amplitude_uso_pre_plano_dias,
    h.bloqueios_cota_antes_primeiro_plano,
    CASE WHEN p.primeiro_plano_em + INTERVAL '30 days' <= x.corte
        THEN h.sucessos_30d_apos_primeiro_plano END AS sucessos_30d_apos_plano_janela_completa,
    e.primeiro_download_em AT TIME ZONE 'UTC' AS primeiro_download_em_utc,
    COALESCE(e.downloads_total, 0) AS downloads_total,
    COALESCE(e.downloads_antes_primeiro_plano, 0) AS downloads_antes_primeiro_plano,
    COALESCE(e.visitas_planos_total, 0) AS visitas_planos_total,
    COALESCE(e.cliques_plano_total, 0) AS cliques_plano_total,
    COALESCE(e.visitas_checkout_total, 0) AS visitas_checkout_total,
    GREATEST(h.ultima_tentativa_em, e.ultimo_evento_em, l.ultimo_login_em) AT TIME ZONE 'UTC' AS ultima_interacao_observada_em_utc,
    -- NULL = janela ainda não completou; nunca substituir por zero no denominador.
    CASE WHEN u.created_at::timestamptz + INTERVAL '7 days' <= x.corte
        THEN h.sucessos_primeiros_7d > 0 END AS ativou_ate_d7,
    CASE WHEN u.created_at::timestamptz + INTERVAL '7 days' <= x.corte
        THEN COALESCE(p.primeiro_plano_em >= u.created_at::timestamptz AND p.primeiro_plano_em < u.created_at::timestamptz + INTERVAL '7 days', FALSE) END AS plano_ate_d7,
    CASE WHEN u.created_at::timestamptz + INTERVAL '30 days' <= x.corte
        THEN COALESCE(p.primeiro_plano_em >= u.created_at::timestamptz AND p.primeiro_plano_em < u.created_at::timestamptz + INTERVAL '30 days', FALSE) END AS plano_ate_d30,
    CASE WHEN u.created_at::timestamptz + INTERVAL '14 days' <= x.corte
        THEN h.sucessos_dias_7_a_13 > 0 END AS usou_na_semana_2,
    CASE WHEN u.created_at::timestamptz + INTERVAL '35 days' <= x.corte
        THEN h.sucessos_dias_28_a_34 > 0 END AS usou_na_semana_5,
    q.used_count AS cota_snapshot_consumida, q.quota_limit AS cota_snapshot_limite,
    COALESCE(a.quota_mode, 'conversion') AS unidade_cota_atual,
    NULLIF(q.window_started_at, '')::timestamptz AT TIME ZONE 'UTC' AS cota_snapshot_inicio_utc,
    NULLIF(q.updated_at, '')::timestamptz AT TIME ZONE 'UTC' AS cota_snapshot_atualizada_utc
FROM gettdone.users u CROSS JOIN parametros x
JOIN uso h ON h.user_id = u.id
LEFT JOIN primeiro_plano p ON p.user_id = u.id
LEFT JOIN plano_atual a ON a.user_id = u.id
LEFT JOIN eventos e ON e.user_id = u.id
LEFT JOIN logins l ON l.user_id = u.id
LEFT JOIN gettdone.usage q ON q.identity_type = 'user' AND q.identity_id = u.id
ORDER BY u.created_at::timestamptz, usuario_ref;
