from __future__ import annotations

import json
import logging
import os
import random
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

LOG = logging.getLogger(__name__)

VALID_CATEGORIES = {
    "home-organization": "Home Organization",
    "kitchen": "Kitchen",
    "decor": "Decor",
    "garden": "Garden",
    "home-office": "Home Office",
    "pets": "Pets",
}

REQUIRED_PRODUCT_FIELDS = (
    "product_id",
    "name",
    "brand",
    "category",
    "subcategory",
    "product_url",
    "merchant",
    "verified_price",
    "currency",
    "product_image_url",
    "main_features",
    "advantages",
    "limitations",
    "relevant_article_topics",
    "verification_status",
    "last_verification_date",
    "affiliate_url",
)


def _is_valid_https_url(url: object) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in {"https", "http"} and bool(parsed.netloc)


def _is_valid_iso_date(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        date.fromisoformat(value.strip()[:10])
        return True
    except ValueError:
        return False


def is_product_verified(product: dict[str, Any]) -> tuple[bool, str]:
    """
    Valida rigorosamente se um produto pode ser tratado como verificado/aprovado.
    Nunca aprova produtos sem fonte confiável, data de verificação, URL válida e preço verificado.
    """
    if not isinstance(product, dict):
        return False, "Item inválido"

    status = str(product.get("verification_status") or "").strip().lower()
    if status != "verified":
        return False, f"Status atual: {status or 'unverified'}"

    source = str(product.get("verification_source") or "").strip()
    if not source:
        return False, "Ausência de verification_source confiável"

    if not _is_valid_iso_date(product.get("last_verification_date")):
        return False, "Ausência de last_verification_date válida"

    if not _is_valid_https_url(product.get("product_url")):
        return False, "Ausência de product_url válida"

    price = product.get("verified_price")
    if not isinstance(price, (int, float)) or price <= 0:
        return False, "Ausência de verified_price válido (> 0)"

    return True, "verified"


def resolve_affiliate_url(
    product: dict[str, Any],
    amazon_associates_tag: str | None = None,
) -> str | None:
    """
    Retorna a URL de afiliado apenas quando disponível ou quando uma tag oficial
    da Amazon Associates estiver configurada para um produto verificado da Amazon.
    Nunca gera links de afiliado falsos.
    """
    explicit = str(product.get("affiliate_url") or "").strip()
    if _is_valid_https_url(explicit):
        return explicit

    verified, _ = is_product_verified(product)
    if not verified:
        return None

    tag = (amazon_associates_tag if amazon_associates_tag is not None else os.getenv("AMAZON_ASSOCIATES_TAG", "")).strip()
    if not tag:
        return None

    product_url = str(product.get("product_url") or "").strip()
    parsed = urlparse(product_url)
    if "amazon." not in parsed.netloc.lower():
        return None

    query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query_params["tag"] = tag
    updated_query = urlencode(query_params)
    return urlunparse(parsed._replace(query=updated_query))


def load_raw_catalog(offers_path: Path) -> list[dict[str, Any]]:
    if not offers_path.exists():
        return []
    try:
        data = json.loads(offers_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            approved = data.get("approved_products") or []
            unverified = data.get("unverified_products") or []
            return [item for item in [*approved, *unverified] if isinstance(item, dict)]
    except json.JSONDecodeError as exc:
        LOG.warning("[ProductCatalog] Erro ao ler %s: %s", offers_path, exc)
    return []


def partition_catalog(products: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Separa estritamente produtos aprovados/verificados de produtos não verificados."""
    approved: list[dict[str, Any]] = []
    unverified: list[dict[str, Any]] = []

    for item in products:
        ok, reason = is_product_verified(item)
        enriched = dict(item)
        enriched["_verification_check"] = reason
        if ok:
            approved.append(enriched)
        else:
            unverified.append(enriched)

    return {
        "approved_products": approved,
        "unverified_products": unverified,
    }


def load_catalog(
    repo_root: Path,
    unverified_out_path: Path | None = None,
) -> dict[str, Any]:
    """
    Carrega `offers.json`, separa produtos aprovados de não verificados
    e opcionalmente persiste os itens não verificados em arquivo separado de revisão.
    """
    offers_path = repo_root / "offers.json"
    raw = load_raw_catalog(offers_path)
    parts = partition_catalog(raw)

    if unverified_out_path is not None:
        unverified_out_path.parent.mkdir(parents=True, exist_ok=True)
        unverified_out_path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "count": len(parts["unverified_products"]),
                    "products": parts["unverified_products"],
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    by_category: dict[str, dict[str, int]] = {}
    for item in raw:
        cat = str(item.get("category") or "Uncategorized")
        bucket = by_category.setdefault(cat, {"total": 0, "approved": 0, "unverified": 0})
        bucket["total"] += 1
        ok, _ = is_product_verified(item)
        if ok:
            bucket["approved"] += 1
        else:
            bucket["unverified"] += 1

    return {
        "total_products": len(raw),
        "approved_count": len(parts["approved_products"]),
        "unverified_count": len(parts["unverified_products"]),
        "by_category": by_category,
        **parts,
    }


def find_matching_products(
    repo_root: Path,
    tag: str,
    topic_keywords: list[str] | None = None,
    verified_only: bool = True,
) -> list[dict[str, Any]]:
    """Encontra produtos compatíveis com uma categoria e tópicos do artigo."""
    catalog = load_catalog(repo_root)
    pool = catalog["approved_products"] if verified_only else (
        catalog["approved_products"] + catalog["unverified_products"]
    )
    kw_set = {k.lower().strip() for k in (topic_keywords or []) if k.strip()}

    scored: list[tuple[int, dict[str, Any]]] = []
    for prod in pool:
        prod_tags = [str(t).lower() for t in (prod.get("tags") or [])]
        cat_slug = str(prod.get("category_slug") or "").lower()
        if tag and tag.lower() not in prod_tags and cat_slug != tag.lower():
            continue

        score = 1
        rel_topics = " ".join(str(t).lower() for t in (prod.get("relevant_article_topics") or []))
        subcat = str(prod.get("subcategory") or "").lower()
        name = str(prod.get("name") or "").lower()
        for kw in kw_set:
            if kw in rel_topics or kw in subcat or kw in name:
                score += 2
        scored.append((score, prod))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [p for _, p in scored]


def pick_verified_offer(repo_root: Path, topic_tag: str) -> dict[str, Any] | None:
    """
    Seleciona um produto verificado para recomendação em artigos no modo `offer`.
    Retorna None caso nenhum produto da categoria esteja verificado.
    """
    matches = find_matching_products(repo_root, tag=topic_tag, verified_only=True)
    if not matches:
        return None
    chosen = dict(random.choice(matches))
    aff_url = resolve_affiliate_url(chosen)
    chosen["link"] = aff_url or chosen.get("product_url") or chosen.get("link", "")
    return chosen


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    repo_root = Path(__file__).resolve().parents[2]
    summary = load_catalog(
        repo_root,
        unverified_out_path=repo_root / "generated" / "unverified_products.json",
    )
    print(
        json.dumps(
            {
                "total_products": summary["total_products"],
                "approved_count": summary["approved_count"],
                "unverified_count": summary["unverified_count"],
                "by_category": summary["by_category"],
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
