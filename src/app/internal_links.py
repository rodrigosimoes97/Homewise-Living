from __future__ import annotations

import logging
import re
from typing import Any

LOG = logging.getLogger(__name__)

_GENERIC_LINK_STOPWORDS = {
    "about", "actually", "after", "again", "already", "always", "another",
    "around", "because", "before", "being", "better", "between", "budget",
    "could", "daily", "design", "designs", "every", "everyday", "first",
    "functional", "great", "guide", "guides", "helpful", "home", "homes",
    "house", "ideas", "improve", "improvement", "inspiring", "interior",
    "into", "just", "keep", "keeping", "learn", "lifestyle", "living",
    "make", "making", "modern", "more", "most", "natural", "need", "needs",
    "never", "organic", "other", "perfect", "practical", "quiet", "really",
    "realistic", "room", "rooms", "simple", "simply", "small", "smart",
    "solutions", "space", "spaces", "start", "starting", "steps", "still",
    "style", "styling", "that", "their", "them", "then", "there", "these",
    "thing", "things", "this", "those", "thoughtful", "through", "tips",
    "today", "transform", "tricks", "under", "upgrade", "upgrades", "using",
    "very", "want", "ways", "week", "weekend", "what", "when", "where",
    "which", "while", "with", "without", "work", "working", "would", "your",
}

_PILLAR_MARKERS = re.compile(
    r"\b(guide|checklist|blueprint|system|essentials|complete|setup|fundamentals|basics)\b",
    re.IGNORECASE,
)

_COMPLEMENTARY_INTENT_PAIRS: dict[str, set[str]] = {
    "informational": {"how_to", "guide", "checklist", "tips", "routine", "mistakes"},
    "commercial_investigation": {"list", "comparison", "guide", "tips"},
    "transactional": {"comparison", "list", "guide"},
    "how_to": {"checklist", "guide", "mistakes", "routine", "tips"},
    "guide": {"how_to", "checklist", "tips", "list"},
    "list": {"guide", "tips", "comparison"},
    "checklist": {"how_to", "guide", "routine"},
    "tips": {"how_to", "guide", "mistakes"},
    "mistakes": {"how_to", "tips", "guide"},
    "routine": {"checklist", "how_to", "tips"},
    "comparison": {"list", "guide"},
}


def _extract_meaningful_terms(text: str) -> set[str]:
    return {
        w.lower()
        for w in re.findall(r"\b[a-z]{4,}\b", (text or "").lower())
        if w.lower() not in _GENERIC_LINK_STOPWORDS
    }


def _infer_simple_intent(title: str, tag: str = "") -> str:
    low = (title or "").lower()
    if low.startswith("how to ") or "step-by-step" in low:
        return "how_to"
    if "mistake" in low or "avoid" in low:
        return "mistakes"
    if "checklist" in low:
        return "checklist"
    if "routine" in low:
        return "routine"
    if re.search(r"\b(best|vs|compare|buying guide|picks)\b", low):
        return "comparison"
    if re.search(r"\b\d+\b", low) or "ideas" in low:
        return "list"
    if "guide" in low or "essentials" in low or "setup" in low:
        return "guide"
    return "tips"


def get_related_internal_links(
    post_content: str,
    all_posts: list[dict[str, Any]],
    current_slug: str,
    limit: int = 3,
    current_tag: str = "",
    current_title: str = "",
    primary_keyword: str = "",
    search_intent: str = "",
) -> list[dict[str, Any]]:
    """
    Seleciona links internos contextualmente relevantes priorizando:
    1. Mesma categoria (`tag`)
    2. Intenção de busca relacionada ou complementar
    3. Sobreposição real de termos de domínio (ignorando palavras genéricas)
    4. Artigos pilares e guias de apoio
    """
    if not all_posts or limit <= 0:
        return []

    source_terms = _extract_meaningful_terms(f"{current_title} {primary_keyword} {post_content}")
    title_kw_terms = _extract_meaningful_terms(f"{current_title} {primary_keyword}")
    resolved_intent = (search_intent or _infer_simple_intent(current_title, current_tag)).lower()
    complementary = _COMPLEMENTARY_INTENT_PAIRS.get(resolved_intent, set())

    scored_posts: list[tuple[int, int, dict[str, Any]]] = []
    same_tag_fallback: list[dict[str, Any]] = []

    for p in all_posts:
        if not isinstance(p, dict):
            continue
        p_slug = str(p.get("slug") or "").strip()
        if not p_slug or p_slug == current_slug:
            continue

        p_title = str(p.get("title") or "")
        p_desc = str(p.get("description") or "")
        p_tag = str(p.get("tag") or "").strip()
        p_intent = _infer_simple_intent(p_title, p_tag)

        p_title_terms = _extract_meaningful_terms(f"{p_title} {p_slug.replace('-', ' ')}")
        p_desc_terms = _extract_meaningful_terms(p_desc)

        title_overlap = len(source_terms & p_title_terms)
        kw_overlap = len(title_kw_terms & p_title_terms)
        desc_overlap = len(source_terms & p_desc_terms)
        total_meaningful_overlap = title_overlap + desc_overlap

        same_cat = bool(current_tag and p_tag == current_tag)
        if same_cat:
            same_tag_fallback.append(p)

        # Evita ligar apenas por coincidência genérica sem categoria nem sobreposição real
        if total_meaningful_overlap == 0 and not same_cat:
            continue

        score = 0
        if same_cat:
            score += 15
        score += kw_overlap * 10
        score += title_overlap * 6
        score += desc_overlap * 2

        if p_intent == resolved_intent or p_intent in complementary:
            score += 6 if same_cat or total_meaningful_overlap > 0 else 0

        if _PILLAR_MARKERS.search(p_title):
            score += 5

        if len(p_desc.split()) >= 14:
            score += 2

        # Exige sinal mínimo de relevância real (mesma categoria OU >=2 termos específicos)
        if score > 0 and (same_cat or title_overlap >= 2 or kw_overlap >= 1):
            scored_posts.append((score, total_meaningful_overlap, p))

    scored_posts.sort(key=lambda x: (x[0], x[1]), reverse=True)

    results: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    for _, _, post_dict in scored_posts:
        slug = str(post_dict.get("slug") or "")
        if slug and slug not in seen_slugs:
            results.append(post_dict)
            seen_slugs.add(slug)
        if len(results) >= limit:
            break

    if len(results) < limit:
        for fallback_post in same_tag_fallback:
            slug = str(fallback_post.get("slug") or "")
            if slug and slug not in seen_slugs:
                results.append(fallback_post)
                seen_slugs.add(slug)
            if len(results) >= limit:
                break

    return results


def detect_keyword_cannibalization(
    title: str,
    primary_keyword: str,
    search_intent: str,
    tag: str,
    existing_posts: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Detecta possível canibalização de palavra-chave antes da criação de um novo artigo.
    """
    target_terms = _extract_meaningful_terms(f"{primary_keyword} {title}")
    if not target_terms:
        return {"has_cannibalization": False, "conflicting_articles": []}

    conflicts: list[dict[str, Any]] = []
    target_intent = (search_intent or _infer_simple_intent(title, tag)).lower()

    for post in existing_posts or []:
        if not isinstance(post, dict):
            continue
        p_slug = str(post.get("slug") or "").strip()
        p_title = str(post.get("title") or "").strip()
        p_tag = str(post.get("tag") or "").strip()
        if not p_slug or not p_title:
            continue

        p_terms = _extract_meaningful_terms(f"{p_title} {p_slug.replace('-', ' ')}")
        if not p_terms:
            continue

        overlap = target_terms & p_terms
        coverage = len(overlap) / len(target_terms)
        jaccard = len(overlap) / max(len(target_terms | p_terms), 1)
        p_intent = _infer_simple_intent(p_title, p_tag)
        same_intent = p_intent == target_intent or (
            target_intent == "informational" and p_intent in {"how_to", "guide", "checklist", "tips"}
        )

        if coverage >= 0.75 or (coverage >= 0.6 and jaccard >= 0.35 and same_intent):
            conflicts.append({
                "slug": p_slug,
                "title": p_title,
                "url": f"/{p_slug}",
                "tag": p_tag,
                "overlap_terms": sorted(overlap),
                "coverage": round(coverage, 2),
                "jaccard": round(jaccard, 2),
                "same_intent": same_intent,
            })

    conflicts.sort(key=lambda c: (c["coverage"], c["jaccard"]), reverse=True)
    return {
        "has_cannibalization": len(conflicts) > 0,
        "conflicting_articles": conflicts[:5],
    }
