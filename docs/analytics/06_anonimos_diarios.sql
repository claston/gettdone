-- Tentativas anônimas, sem supor que fingerprint identifica uma pessoa.
SELECT COUNT(*) OVER () AS linhas_resultado_total,
    (created_at::timestamptz AT TIME ZONE 'America/Sao_Paulo')::date AS dia_brasil,
    conversion_type AS tipo_conversao, status AS status_original, error_code,
    COUNT(*) AS tentativas, COUNT(DISTINCT anonymous_fingerprint) AS identificadores_distintos_no_grupo,
    COUNT(*) FILTER (WHERE LOWER(TRIM(status)) IN ('sucesso', 'success', 'completed')) AS sucessos,
    COUNT(*) FILTER (WHERE LOWER(TRIM(status)) IN ('falha', 'failed', 'failure', 'error')) AS falhas,
    COUNT(*) FILTER (WHERE error_code IN ('quota_exceeded', 'weekly_quota_exceeded',
        'monthly_pages_quota_exceeded', 'pro_monthly_pages_quota_exceeded')) AS bloqueios_cota,
    COUNT(*) FILTER (WHERE error_code IN ('file_too_large', 'pages_limit_exceeded')) AS bloqueios_tamanho_paginas
FROM gettdone.anonymous_conversion_events
WHERE created_at::timestamptz < CURRENT_TIMESTAMP
GROUP BY dia_brasil, conversion_type, status, error_code
ORDER BY dia_brasil, tipo_conversao, status_original, error_code;
