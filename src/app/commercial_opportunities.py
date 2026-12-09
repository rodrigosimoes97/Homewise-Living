from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .editorial_audit import extract_main_body_html
from .product_catalog import load_catalog
from .trend_research import classify_search_intent

LOG = logging.getLogger(__name__)

CLASSIFICATIONS = (
    "Informational",
    "Commercial potential",
    "High commercial potential",
    "Product buying guide opportunity",
)

_HIGH_COMMERCIAL_TERMS = (
    "gifts",
    "gift",
    "buy",
    "buying",
    "best ",
    "product",
    "products",
    "storage boxes",
    "storage bed",
    "rug",
    "rugs",
    "sectional",
    "curtains",
    "containers",
    "containers",
    "furniture",
    "cabinet",
    "cabinets",
    "appliances",
    "tools",
    "gadgets",
    "rack",
    "shelves",
    "bins",
    "nightstand",
)

_COMMERCIAL_CONTEXT_TERMS = (
    "storage",
    "organize",
    "organization",
    "kitchen",
    "desk",
    "office",
    "lamp",
    "lighting",
    "bed",
    "mattress",
    "pillow",
    "towel",
    "garden",
    "planter",
    "pots",
    "pet",
    "laundry",
    "makeover",
    "upgrade",
    "upgrades",
)

_NON_MONETIZABLE_EDITORIAL_PATTERNS = (
    r"\bdid zendaya\b",
    r"\bmansion\b",
    r"\b1929 apartment\b",
    r"\b1962 bathroom\b",
    r"\blisbon home\b",
    r"\bmixed cottagecore\b",
    r"\bcontroversial feature\b",
)


def _score_product_relevance(
    text_blob: str,
    tag: str,
    products: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    blob_lower = text_blob.lower()
    matched: list[dict[str, Any]] = []

    for prod in products:
        prod_tags = [str(t).lower() for t in (prod.get("tags") or [])]
        cat_slug = str(prod.get("category_slug") or "").lower()
        if tag and tag.lower() not in prod_tags and cat_slug != tag.lower():
            continue

        score = 1
        subcat_words = [w for w in re.findall(r"\b[a-z]{4,}\b", str(prod.get("subcategory") or "").lower())]
        name_words = [w for w in re.findall(r"\b[a-z]{4,}\b", str(prod.get("name") or "").lower())]
        topic_words = [
            w for t in (prod.get("relevant_article_topics") or [])
            for w in re.findall(r"\b[a-z]{4,}\b", str(t).lower())
        ]

        hits = 0
        for kw in set(subcat_words + name_words + topic_words):
            if kw in blob_lower:
                hits += 1
        score += hits * 2

        if hits >= 1:
            matched.append({
                "product_id": prod.get("product_id"),
                "name": prod.get("name"),
                "brand": prod.get("brand"),
                "verification_status": prod.get("verification_status"),
                "relevance_score": score,
            })

    matched.sort(key=lambda m: m["relevance_score"], reverse=True)
    return matched[:5]


def classify_commercial_opportunity(
    article: dict[str, Any],
    verified_products: list[dict[str, Any]],
    staged_products: list[dict[str, Any]],
    keyword_opportunities: list[dict[str, Any]] | None = None,
    gsc_page_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Classifica um artigo em uma das 4 categorias:
    - Informational
    - Commercial potential
    - High commercial potential
    - Product buying guide opportunity
    Nunca força recomendações afiliadas em artigos puramente informacionais.
    """
    slug = str(article.get("slug") or "").strip()
    title = str(article.get("title") or "").strip()
    tag = str(article.get("tag") or "").strip()
    body_text = str(article.get("body_text") or "").strip()
    headings = [str(h) for h in (article.get("headings") or [])]

    combined_title = f"{title} {slug.replace('-', ' ')}".lower()
    combined_all = f"{combined_title} {' '.join(headings)} {body_text}".lower()

    search_intent = classify_search_intent(title, tag)
    verified_matches = _score_product_relevance(combined_all, tag, verified_products)
    staged_matches = _score_product_relevance(combined_all, tag, staged_products)

    # Verifica se é conteúdo editorial/notícia/tour sem intenção de compra
    is_editorial_story = any(re.search(pat, combined_title) for pat in _NON_MONETIZABLE_EDITORIAL_PATTERNS)

    high_hits = sum(1 for term in _HIGH_COMMERCIAL_TERMS if term in combined_title)
    body_commercial_hits = sum(1 for term in _COMMERCIAL_CONTEXT_TERMS if term in combined_all)

    # Verifica oportunidades de keywords associadas
    related_kw_opps = [
        opp.get("primary_keyword")
        for opp in (keyword_opportunities or [])
        if opp.get("tag") == tag and any(
            tok in combined_title for tok in str(opp.get("primary_keyword") or "").split() if len(tok) >= 4
        )
    ]

    gsc_clicks = int((gsc_page_metrics or {}).get("clicks", 0))
    gsc_impressions = int((gsc_page_metrics or {}).get("impressions", 0))

    has_product_list_structure = (
        len(headings) >= 5 or bool(re.search(r"\b(best|top|items|gifts|tools|essentials|ideas|picks)\b", combined_title))
    )

    score = 0
    if not is_editorial_story:
        score += min(40, high_hits * 20)
        score += min(25, body_commercial_hits * 4)
        if search_intent in {"comparison", "list"}:
            score += 20
        elif search_intent in {"tips", "guide", "checklist"}:
            score += 10
        if verified_matches:
            score += 15
        elif staged_matches:
            score += 10
        if gsc_impressions >= 100 or gsc_clicks >= 5:
            score += 10

    if is_editorial_story or score < 25:
        classification = "Informational"
        action = "Manter estritamente informativo sem inserção forçada de links de afiliado."
    elif (
        ("gifts" in combined_title or "best " in combined_title or search_intent == "comparison" or high_hits >= 2)
        and has_product_list_structure
    ):
        classification = "Product buying guide opportunity"
        action = (
            "Priorizar verificação de produtos do catálogo e estruturar guia comparativo com especificações, prós/contras e disclosure FTC."
            if verified_matches or staged_matches
            else "Mapear e verificar produtos reais antes de converter em guia de compra."
        )
    elif score >= 55:
        classification = "High commercial potential"
        action = "Adicionar caixa de recomendação contextual (somente com produtos verificados) e tabela comparativa."
    else:
        classification = "Commercial potential"
        action = "Avaliar inclusão pontual de 1–2 soluções verificadas onde houver aderência natural ao problema do leitor."

    return {
        "slug": slug,
        "url": f"/{slug}",
        "title": title,
        "tag": tag,
        "search_intent": search_intent,
        "commercial_score": min(100, score),
        "classification": classification,
        "available_verified_products": verified_matches,
        "staged_catalog_products": staged_matches,
        "related_keyword_opportunities": related_kw_opps[:5],
        "gsc_performance": {
            "available": gsc_page_metrics is not None,
            "clicks": gsc_clicks,
            "impressions": gsc_impressions,
        },
        "recommended_action": action,
    }


def analyze_commercial_opportunities(
    repo_root: Path,
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Analisa todos os artigos publicados em `docs/` e gera `generated/reports/commercial_opportunities.json`."""
    docs_dir = repo_root / "docs"
    posts_path = docs_dir / "posts.json"
    posts: list[dict[str, Any]] = []
    if posts_path.exists():
        try:
            raw = json.loads(posts_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                posts = [p for p in raw if isinstance(p, dict)]
        except json.JSONDecodeError:
            posts = []

    catalog = load_catalog(repo_root)
    verified_products = catalog["approved_products"]
    staged_products = catalog["unverified_products"]

    kw_path = repo_root / "generated" / "keyword_opportunities.json"
    kw_opps: list[dict[str, Any]] = []
    if kw_path.exists():
        try:
            kw_data = json.loads(kw_path.read_text(encoding="utf-8"))
            kw_opps = kw_data.get("opportunities", []) if isinstance(kw_data, dict) else []
        except json.JSONDecodeError:
            kw_opps = []

    gsc_path = repo_root / "generated" / "google_search_performance.json"
    gsc_by_slug: dict[str, dict[str, Any]] = {}
    gsc_available = False
    if gsc_path.exists():
        try:
            gsc_data = json.loads(gsc_path.read_text(encoding="utf-8"))
            if isinstance(gsc_data, dict) and gsc_data.get("status") == "ok":
                gsc_available = True
                for row in gsc_data.get("pages", []):
                    page_url = str(row.get("page") or "").rstrip("/")
                    page_slug = page_url.rsplit("/", 1)[-1].replace(".html", "")
                    if page_slug:
                        gsc_by_slug[page_slug] = row
        except json.JSONDecodeError:
            pass

    results: list[dict[str, Any]] = []
    for post in posts:
        slug = str(post.get("slug") or "").strip()
        if not slug:
            continue
        html_file = docs_dir / f"{slug}.html"
        headings: list[str] = []
        body_text = str(post.get("description") or "")
        if html_file.exists():
            raw_html = html_file.read_text(encoding="utf-8", errors="replace")
            _, _, body_raw = extract_main_body_html(raw_html)
            soup = BeautifulSoup(body_raw, "html.parser")
            headings = [h.get_text(" ", strip=True) for h in soup.find_all(["h2", "h3"])]
            body_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

        article_ctx = {
            "slug": slug,
            "title": post.get("title", ""),
            "tag": post.get("tag", ""),
            "headings": headings,
            "body_text": body_text,
        }
        entry = classify_commercial_opportunity(
            article=article_ctx,
            verified_products=verified_products,
            staged_products=staged_products,
            keyword_opportunities=kw_opps,
            gsc_page_metrics=gsc_by_slug.get(slug),
        )
        results.append(entry)

    results.sort(key=lambda r: r["commercial_score"], reverse=True)

    counts = {cls: 0 for cls in CLASSIFICATIONS}
    for r in results:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gsc_data_used": gsc_available,
        "catalog_verified_products_available": len(verified_products),
        "catalog_staged_products_available": len(staged_products),
        "summary": {
            "total_articles_analyzed": len(results),
            "by_classification": counts,
        },
        "articles": results,
    }

    target_path = report_path or (repo_root / "generated" / "reports" / "commercial_opportunities.json")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("[CommercialOpportunities] Relatório salvo em %s (%d artigos)", target_path, len(results))
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    repo_root = Path(__file__).resolve().parents[2]
    report = analyze_commercial_opportunities(repo_root=repo_root)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
