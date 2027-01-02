-- Registrados: uma linha por usuário/dia/evento/plano/formato.
-- Anônimos: agregado por dia/evento/plano/formato; sem ligação com cadastros.
-- Contagens de identidades distintas não são aditivas entre dias ou grupos.
SELECT COUNT(*) OVER () AS linhas_resultado_total, e.identity_type AS tipo_identidade,
    CASE WHEN e.identity_type = 'registered' THEN MD5('registered:' || e.identity_id) END AS usuario_ref,
    (e.created_at::timestamptz AT TIME ZONE 'America/Sao_Paulo')::date AS dia_brasil,
    e.event_type, e.plan_code, e.download_format,
    COUNT(*) AS eventos, COUNT(DISTINCT e.identity_id) AS identidades_distintas_no_grupo,
    COUNT(DISTINCT e.processing_id) AS processamentos_distintos_no_grupo,
    MIN(e.created_at::timestamptz) AT TIME ZONE 'UTC' AS primeiro_evento_grupo_utc,
    MAX(e.created_at::timestamptz) AT TIME ZONE 'UTC' AS ultimo_evento_grupo_utc
FROM gettdone.product_events e LEFT JOIN gettdone.users u ON e.identity_type = 'registered' AND u.id = e.identity_id
WHERE e.created_at::timestamptz < CURRENT_TIMESTAMP
    AND (e.identity_type = 'anonymous' OR (u.id IS NOT NULL AND NOT u.is_admin))
GROUP BY e.identity_type, usuario_ref, dia_brasil, e.event_type, e.plan_code, e.download_format
ORDER BY dia_brasil, tipo_identidade, usuario_ref, e.event_type, e.plan_code, e.download_format;
