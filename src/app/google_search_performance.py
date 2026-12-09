from __future__ import annotations

import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

LOG = logging.getLogger(__name__)

GSC_READONLY_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

_COMMERCIAL_QUERY_PATTERN = re.compile(
    r"\b(best|top|review|reviews|buying guide|buy|price|worth it|vs|compare|comparison|organizer|storage|bins|containers|gifts|tools|gadgets|lamp|rug|bed|chair|desk|rack|fountain|skillet|knife|planter)\b",
    re.IGNORECASE,
)


def _sanitize_error_message(exc: Exception) -> str:
    """Remove possíveis tokens ou segredos de mensagens de erro antes de logar ou salvar."""
    msg = f"{type(exc).__name__}: {exc}"
    msg = re.sub(r"(ya29\.[A-Za-z0-9\-_]+|AIza[A-Za-z0-9\-_]+|1//[A-Za-z0-9\-_]+)", "[REDACTED]", msg)
    msg = re.sub(r"(client_secret|refresh_token|access_token|private_key)=[^&\s]+", r"\1=[REDACTED]", msg, flags=re.IGNORECASE)
    return msg


def _load_gsc_credentials() -> tuple[Any | None, str]:
    """
    Carrega credenciais OAuth2 ou JSON para Google Search Console sem expor segredos em logs.
    Suporta:
    - OAuth2 via variáveis: GSC_CLIENT_ID, GSC_CLIENT_SECRET, GSC_REFRESH_TOKEN
    - Arquivo JSON via: GSC_CREDENTIALS_JSON (caminho de arquivo OAuth authorized_user ou service_account)
    """
    client_id = os.getenv("GSC_CLIENT_ID", "").strip()
    client_secret = os.getenv("GSC_CLIENT_SECRET", "").strip()
    refresh_token = os.getenv("GSC_REFRESH_TOKEN", "").strip()

    if client_id and client_secret and refresh_token:
        try:
            from google.oauth2.credentials import Credentials

            creds = Credentials(
                token=None,
                refresh_token=refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=client_id,
                client_secret=client_secret,
                scopes=[GSC_READONLY_SCOPE],
            )
            return creds, "oauth2_env"
        except Exception as exc:
            LOG.warning("[GSC] Falha ao inicializar credenciais OAuth2 de ambiente: %s", _sanitize_error_message(exc))
            return None, f"oauth2_init_error: {_sanitize_error_message(exc)}"

    cred_path_raw = os.getenv("GSC_CREDENTIALS_JSON", "").strip()
    if cred_path_raw:
        cred_path = Path(cred_path_raw)
        if not cred_path.exists() or not cred_path.is_file():
            return None, "missing_credentials_file"
        try:
            payload = json.loads(cred_path.read_text(encoding="utf-8"))
            cred_type = str(payload.get("type") or "").strip().lower()
            if cred_type == "service_account":
                from google.oauth2 import service_account

                creds = service_account.Credentials.from_service_account_file(
                    str(cred_path),
                    scopes=[GSC_READONLY_SCOPE],
                )
                return creds, "service_account_file"

            from google.oauth2.credentials import Credentials

            creds = Credentials.from_authorized_user_file(
                str(cred_path),
                scopes=[GSC_READONLY_SCOPE],
            )
            return creds, "authorized_user_file"
        except Exception as exc:
            LOG.warning("[GSC] Falha ao ler arquivo de credenciais GSC: %s", _sanitize_error_message(exc))
            return None, f"credentials_file_error: {_sanitize_error_message(exc)}"

    return None, "credentials_not_configured"


def _build_gsc_service(credentials: Any) -> Any:
    from googleapiclient.discovery import build

    return build("searchconsole", "v1", credentials=credentials, cache_discovery=False)


def _query_search_analytics(
    service: Any,
    site_url: str,
    start_date: str,
    end_date: str,
    dimensions: list[str],
    row_limit: int = 500,
) -> list[dict[str, Any]]:
    body = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": dimensions,
        "rowLimit": row_limit,
    }
    response = service.searchanalytics().query(siteUrl=site_url, body=body).execute()
    rows = response.get("rows", []) if isinstance(response, dict) else []
    normalized: list[dict[str, Any]] = []
    for row in rows:
        keys = row.get("keys", [])
        entry: dict[str, Any] = {
            "clicks": int(row.get("clicks", 0)),
            "impressions": int(row.get("impressions", 0)),
            "ctr": round(float(row.get("ctr", 0.0)), 4),
            "position": round(float(row.get("position", 0.0)), 2),
        }
        for idx, dim in enumerate(dimensions):
            entry[dim] = keys[idx] if idx < len(keys) else ""
        normalized.append(entry)
    return normalized


def analyze_search_console_data(
    pages_current: list[dict[str, Any]],
    queries_current: list[dict[str, Any]],
    page_queries: list[dict[str, Any]] | None = None,
    pages_previous: list[dict[str, Any]] | None = None,
    countries: list[dict[str, Any]] | None = None,
    devices: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Analisa dados estruturados do Google Search Console para identificar:
    - Artigos com altas impressões e baixo CTR
    - Queries com oportunidade de melhoria de ranking (posições 4–20)
    - Artigos perdendo visibilidade orgânica vs período anterior
    - Páginas com intenção de busca comercial
    - Palavras-chave que já geram tráfego orgânico
    """
    high_impr_low_ctr = [
        {
            "page": row.get("page", ""),
            "impressions": int(row.get("impressions", 0)),
            "clicks": int(row.get("clicks", 0)),
            "ctr": float(row.get("ctr", 0.0)),
            "position": float(row.get("position", 0.0)),
            "recommended_action": "Melhorar title tag, meta description e alinhamento com promessa do snippet.",
        }
        for row in pages_current
        if int(row.get("impressions", 0)) >= 50 and float(row.get("ctr", 0.0)) < 0.025
    ]
    high_impr_low_ctr.sort(key=lambda r: r["impressions"], reverse=True)

    ranking_opportunities = [
        {
            "query": row.get("query", ""),
            "impressions": int(row.get("impressions", 0)),
            "clicks": int(row.get("clicks", 0)),
            "ctr": float(row.get("ctr", 0.0)),
            "position": float(row.get("position", 0.0)),
            "recommended_action": "Reforçar cobertura semântica, FAQ e links internos para avançar ao Top 3.",
        }
        for row in queries_current
        if 4.0 <= float(row.get("position", 0.0)) <= 20.0 and int(row.get("impressions", 0)) >= 20
    ]
    ranking_opportunities.sort(key=lambda r: (r["impressions"], -r["position"]), reverse=True)

    prev_map = {str(r.get("page", "")): r for r in (pages_previous or []) if r.get("page")}
    visibility_losing: list[dict[str, Any]] = []
    for row in pages_current:
        page = str(row.get("page", ""))
        prev = prev_map.get(page)
        if not prev:
            continue
        prev_imp = int(prev.get("impressions", 0))
        curr_imp = int(row.get("impressions", 0))
        if prev_imp >= 20 and curr_imp < prev_imp * 0.75:
            drop_pct = round(((prev_imp - curr_imp) / prev_imp) * 100, 1)
            visibility_losing.append({
                "page": page,
                "previous_impressions": prev_imp,
                "current_impressions": curr_imp,
                "previous_clicks": int(prev.get("clicks", 0)),
                "current_clicks": int(row.get("clicks", 0)),
                "impression_drop_pct": drop_pct,
                "recommended_action": "Auditar frescor do conteúdo, intenção da SERP e links internos.",
            })
    visibility_losing.sort(key=lambda r: r["impression_drop_pct"], reverse=True)

    commercial_by_page: dict[str, dict[str, Any]] = {}
    for pq in (page_queries or []):
        page = str(pq.get("page", ""))
        query = str(pq.get("query", ""))
        if not page or not query:
            continue
        if _COMMERCIAL_QUERY_PATTERN.search(query):
            bucket = commercial_by_page.setdefault(
                page,
                {"page": page, "commercial_queries": [], "total_impressions": 0, "total_clicks": 0},
            )
            bucket["commercial_queries"].append(query)
            bucket["total_impressions"] += int(pq.get("impressions", 0))
            bucket["total_clicks"] += int(pq.get("clicks", 0))

    for row in pages_current:
        page = str(row.get("page", ""))
        if page and _COMMERCIAL_QUERY_PATTERN.search(page.replace("-", " ")) and page not in commercial_by_page:
            commercial_by_page[page] = {
                "page": page,
                "commercial_queries": [],
                "total_impressions": int(row.get("impressions", 0)),
                "total_clicks": int(row.get("clicks", 0)),
            }

    commercial_intent_pages = sorted(
        commercial_by_page.values(),
        key=lambda item: (item["total_clicks"], item["total_impressions"]),
        reverse=True,
    )

    traffic_keywords = [
        {
            "query": row.get("query", ""),
            "clicks": int(row.get("clicks", 0)),
            "impressions": int(row.get("impressions", 0)),
            "ctr": float(row.get("ctr", 0.0)),
            "position": float(row.get("position", 0.0)),
        }
        for row in queries_current
        if int(row.get("clicks", 0)) > 0
    ]
    traffic_keywords.sort(key=lambda r: (r["clicks"], r["impressions"]), reverse=True)

    return {
        "pages": pages_current,
        "queries": queries_current,
        "countries": countries or [],
        "devices": devices or [],
        "insights": {
            "high_impression_low_ctr_articles": high_impr_low_ctr[:30],
            "ranking_improvement_opportunities": ranking_opportunities[:40],
            "visibility_losing_articles": visibility_losing[:30],
            "commercial_intent_pages": commercial_intent_pages[:30],
            "traffic_generating_keywords": traffic_keywords[:50],
        },
        "summary": {
            "total_pages": len(pages_current),
            "total_queries": len(queries_current),
            "total_clicks": sum(int(r.get("clicks", 0)) for r in pages_current),
            "total_impressions": sum(int(r.get("impressions", 0)) for r in pages_current),
            "high_impression_low_ctr_count": len(high_impr_low_ctr),
            "ranking_opportunities_count": len(ranking_opportunities),
            "visibility_losing_count": len(visibility_losing),
            "commercial_intent_pages_count": len(commercial_intent_pages),
            "traffic_keywords_count": len(traffic_keywords),
        },
    }


def fetch_and_store_search_performance(
    repo_root: Path,
    site_url: str | None = None,
    days: int = 28,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """
    Consulta a Google Search Console API e grava o relatório processado em
    `generated/google_search_performance.json`.
    Funciona graciosamente quando credenciais não estão disponíveis.
    """
    target_path = out_path or (repo_root / "generated" / "google_search_performance.json")
    resolved_site = (site_url or os.getenv("GSC_SITE_URL") or os.getenv("BASE_URL") or "https://homewise-living.pages.dev").strip()
    if resolved_site.startswith("http") and not resolved_site.endswith("/"):
        resolved_site = f"{resolved_site}/"

    end_dt = date.today() - timedelta(days=2)  # GSC tem atraso típico de ~2 dias
    start_dt = end_dt - timedelta(days=max(1, days) - 1)
    prev_end_dt = start_dt - timedelta(days=1)
    prev_start_dt = prev_end_dt - timedelta(days=max(1, days) - 1)

    creds, auth_info = _load_gsc_credentials()
    if creds is None:
        payload = {
            "status": "unavailable",
            "reason": auth_info,
            "site_url": resolved_site,
            "date_range": {"start_date": start_dt.isoformat(), "end_date": end_dt.isoformat()},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            **analyze_search_console_data([], []),
        }
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        LOG.info("[GSC] Credenciais indisponíveis (%s); relatório fallback salvo em %s", auth_info, target_path)
        return payload

    try:
        service = _build_gsc_service(creds)
        pages_curr = _query_search_analytics(service, resolved_site, start_dt.isoformat(), end_dt.isoformat(), ["page"])
        queries_curr = _query_search_analytics(service, resolved_site, start_dt.isoformat(), end_dt.isoformat(), ["query"])
        page_queries = _query_search_analytics(service, resolved_site, start_dt.isoformat(), end_dt.isoformat(), ["page", "query"], row_limit=1000)
        pages_prev = _query_search_analytics(service, resolved_site, prev_start_dt.isoformat(), prev_end_dt.isoformat(), ["page"])
        countries = _query_search_analytics(service, resolved_site, start_dt.isoformat(), end_dt.isoformat(), ["country"], row_limit=50)
        devices = _query_search_analytics(service, resolved_site, start_dt.isoformat(), end_dt.isoformat(), ["device"], row_limit=10)

        analyzed = analyze_search_console_data(
            pages_current=pages_curr,
            queries_current=queries_curr,
            page_queries=page_queries,
            pages_previous=pages_prev,
            countries=countries,
            devices=devices,
        )
        payload = {
            "status": "ok",
            "auth_mode": auth_info,
            "site_url": resolved_site,
            "date_range": {"start_date": start_dt.isoformat(), "end_date": end_dt.isoformat()},
            "comparison_range": {"start_date": prev_start_dt.isoformat(), "end_date": prev_end_dt.isoformat()},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            **analyzed,
        }
    except Exception as exc:
        safe_err = _sanitize_error_message(exc)
        LOG.warning("[GSC] Erro ao consultar Search Console API: %s", safe_err)
        payload = {
            "status": "error",
            "reason": safe_err,
            "site_url": resolved_site,
            "date_range": {"start_date": start_dt.isoformat(), "end_date": end_dt.isoformat()},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            **analyze_search_console_data([], []),
        }

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("[GSC] Dados salvos em %s (status=%s)", target_path, payload["status"])
    return payload


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    repo_root = Path(__file__).resolve().parents[2]
    data = fetch_and_store_search_performance(repo_root=repo_root)
    print(json.dumps({"status": data["status"], "reason": data.get("reason", ""), "summary": data["summary"]}, indent=2))


if __name__ == "__main__":
    main()
