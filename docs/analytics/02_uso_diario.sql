-- Uma linha por usuário/dia/tipo/situação de plano/status/erro.
-- Os grupos são aditivos para tentativas; não some dias nem usuários distintos.
WITH planos AS (
    SELECT s.user_id, s.started_at::timestamptz AS inicio,
        NULLIF(s.ended_at, '')::timestamptz AS fim, s.status, p.price_cents
    FROM gettdone.user_plan_subscriptions s JOIN gettdone.plan_versions p ON p.id = s.plan_version_id
), base AS (
    SELECT c.*, c.created_at::timestamptz AS instante,
        LOWER(TRIM(c.status)) IN ('sucesso', 'success', 'completed') AS sucesso,
        LOWER(TRIM(c.status)) IN ('falha', 'failed', 'failure', 'error') AS falha
    FROM gettdone.user_conversions c JOIN gettdone.users u ON u.id = c.user_id
    WHERE NOT u.is_admin AND c.created_at::timestamptz < CURRENT_TIMESTAMP
), classificada AS (
    SELECT b.*,
        CASE WHEN EXISTS (SELECT 1 FROM planos p WHERE p.user_id = b.user_id AND p.price_cents > 0
            AND p.inicio <= b.instante AND (p.fim > b.instante OR (p.fim IS NULL AND p.status = 'active')))
            THEN 'durante_plano_comercial'
        WHEN EXISTS (SELECT 1 FROM planos p WHERE p.user_id = b.user_id
            AND p.inicio <= b.instante AND p.fim IS NULL AND p.status <> 'active')
            THEN 'intervalo_plano_indeterminado'
        WHEN EXISTS (SELECT 1 FROM planos p WHERE p.user_id = b.user_id AND p.price_cents <= 0
            AND p.inicio <= b.instante AND (p.fim > b.instante OR (p.fim IS NULL AND p.status = 'active')))
            THEN 'durante_plano_sem_preco'
        WHEN EXISTS (SELECT 1 FROM planos p WHERE p.user_id = b.user_id AND p.price_cents > 0 AND p.inicio <= b.instante)
            THEN 'apos_plano_comercial_sem_plano'
        ELSE 'antes_primeiro_plano_comercial' END AS fase_plano
    FROM base b
)
SELECT COUNT(*) OVER () AS linhas_resultado_total, MD5('registered:' || user_id) AS usuario_ref,
    (instante AT TIME ZONE 'America/Sao_Paulo')::date AS dia_brasil,
    fase_plano, conversion_type AS tipo_conversao, status AS status_original,
    error_code, error_subcode,
    COUNT(*) AS tentativas,
    COUNT(*) FILTER (WHERE sucesso) AS sucessos,
    COUNT(*) FILTER (WHERE falha) AS falhas,
    COUNT(*) FILTER (WHERE NOT sucesso AND NOT falha) AS outros_status,
    COUNT(*) FILTER (WHERE error_code IN ('quota_exceeded', 'weekly_quota_exceeded',
        'monthly_pages_quota_exceeded', 'pro_monthly_pages_quota_exceeded')) AS bloqueios_cota,
    COUNT(*) FILTER (WHERE error_code IN ('file_too_large', 'pages_limit_exceeded')) AS bloqueios_tamanho_paginas,
    COUNT(*) FILTER (WHERE sucesso AND pages_count IS NULL) AS sucessos_sem_contagem_paginas,
    SUM(pages_count) FILTER (WHERE sucesso) AS paginas_sucesso_conhecidas,
    SUM(transactions_count) FILTER (WHERE sucesso) AS transacoes_extraidas,
    COUNT(*) FILTER (WHERE ocr_used) AS tentativas_com_ocr,
    COUNT(*) FILTER (WHERE sucesso AND (canonical_warning_transactions_count > 0
        OR balance_consistency_failed > 0)) AS sucessos_com_alertas,
    MIN(instante) AT TIME ZONE 'UTC' AS primeira_tentativa_grupo_utc,
    MAX(instante) AT TIME ZONE 'UTC' AS ultima_tentativa_grupo_utc
FROM classificada
GROUP BY user_id, dia_brasil, fase_plano, conversion_type, status, error_code, error_subcode
ORDER BY dia_brasil, usuario_ref, fase_plano, tipo_conversao, status_original, error_code, error_subcode;
