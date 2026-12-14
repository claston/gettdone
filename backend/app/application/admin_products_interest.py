"""Aggregate consented product-page interest; identities are not verified people."""

PRODUCTS = {
    "documentos": "Central de Documentos",
    "financeiro": "Central Financeira",
    "contabil": "Lançamentos Contábeis",
    "geral": "Conversa sobre as soluções",
}


def products_interest(service, conn, *, start_at, end_at, identity_type):
    identity_filter = "" if identity_type == "all" else " AND e.identity_type=?"
    params = (start_at, end_at) + (() if identity_type == "all" else (identity_type,))
    paths = tuple(f"/produtos.html#{product}" for product in PRODUCTS)
    placeholders = ",".join("?" for _ in paths)
    cte = f"""WITH events AS (
        SELECT e.* FROM product_events e
        WHERE e.created_at>=? AND e.created_at<=? {identity_filter}
        AND e.identity_id<>'' AND e.identity_type IN ('registered','anonymous')
        AND ((e.event_type='products_page_view' AND e.page_path='/produtos.html')
          OR (e.event_type='products_whatsapp_click' AND e.page_path IN ({placeholders})))
        AND NOT EXISTS (SELECT 1 FROM users u
          WHERE e.identity_type='registered' AND u.id=e.identity_id AND u.is_admin)
    ) """
    params += paths
    row = service._fetchone(conn, cte + """, visitors AS (
        SELECT identity_type,identity_id,
          SUM(CASE WHEN event_type='products_page_view' THEN 1 ELSE 0 END) AS views,
          SUM(CASE WHEN event_type='products_whatsapp_click' THEN 1 ELSE 0 END) AS clicks,
          MIN(CASE WHEN event_type='products_page_view' THEN created_at END) AS first_visit,
          MAX(CASE WHEN event_type='products_whatsapp_click' THEN created_at END) AS last_click
        FROM events GROUP BY identity_type,identity_id
    ) SELECT COALESCE(SUM(views),0) AS views_count,
        COALESCE(SUM(CASE WHEN views>0 THEN 1 ELSE 0 END),0) AS visitors_count,
        COALESCE(SUM(clicks),0) AS whatsapp_clicks_count,
        COALESCE(SUM(CASE WHEN last_click>=first_visit THEN 1 ELSE 0 END),0) AS interested_visitors_count
      FROM visitors""", params)
    result = {name: int(row[name]) for name in (
        "views_count", "visitors_count", "whatsapp_clicks_count", "interested_visitors_count")}
    result["interest_rate"] = (round(100 * result["interested_visitors_count"] / result["visitors_count"], 1)
                               if result["visitors_count"] else None)
    rows = service._fetchall(conn, cte + """, product_visitors AS (
        SELECT page_path,identity_type,identity_id,COUNT(*) AS clicks FROM events
        WHERE event_type='products_whatsapp_click' GROUP BY page_path,identity_type,identity_id
    ) SELECT page_path,SUM(clicks) AS clicks,COUNT(*) AS visitors FROM product_visitors GROUP BY page_path""", params)
    indexed = {row["page_path"]: dict(row) for row in rows}
    result["products"] = [{"product": code, "label": label,
        "clicks_count": int(indexed.get(f"/produtos.html#{code}", {}).get("clicks", 0)),
        "visitors_count": int(indexed.get(f"/produtos.html#{code}", {}).get("visitors", 0))}
        for code, label in PRODUCTS.items()]
    return result
