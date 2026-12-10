from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

from .pinterest_seo import AUTHENTIC_US_PINTEREST_KEYWORDS, detect_search_intent
from .topics import TOPICS

LOG = logging.getLogger(__name__)

RSS_FEEDS = [
    "https://www.apartmenttherapy.com/main.rss",
    "https://www.thespruce.com/feed",
    "https://www.architecturaldigest.com/feed/rss",
    "https://www.bhg.com/feed",
    "https://www.bobvila.com/feed",
]

REDDIT_URLS = [
    "https://www.reddit.com/r/HomeImprovement/top/.json?t=day&limit=15",
    "https://www.reddit.com/r/organization/top/.json?t=day&limit=15",
    "https://www.reddit.com/r/InteriorDesign/top/.json?t=day&limit=15",
    "https://www.reddit.com/r/cozyplaces/top/.json?t=day&limit=15",
    "https://www.reddit.com/r/gardening/top/.json?t=day&limit=15",
    "https://www.reddit.com/r/CleaningTips/top/.json?t=day&limit=15",
]

_FIRST_PERSON_OR_NEWS_PATTERNS = [
    r"\b(i|my|me|we|our|she|he|her|his|they|their)\b",
    r"\$\d",
    r"\b(million|billion|cyber monday|black friday|prime day|sale|sales|deals|discount|promo)\b",
    r"\b(celebrity|zendaya|holland|jensen|huang|mansion|house tour|couples|couple|lisbon|apartment tour)\b",
    r"\b(anthropologie|west elm|pottery barn|ikea|target|walmart|amazon|terrain|wayfair)\b",
    r"\b(bought|buy a|just made|revealed|controversial|shocking|obsessed)\b",
]

_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "for", "with", "this", "that",
    "your", "from", "how", "to", "of", "in", "on", "at", "is", "it",
    "you", "we", "be", "can", "more", "what", "why", "when", "which",
    "make", "keep", "into", "their", "our", "all", "are", "best", "smart",
    "ideas", "tips", "guide", "home", "homes",
}

_TAG_KEYWORDS: dict[str, list[str]] = {
    "home-organization": ["organize", "organization", "storage", "closet", "pantry", "declutter", "shelf", "shelves", "containers", "laundry", "entryway"],
    "kitchen": ["kitchen", "cooking", "meal prep", "cookware", "appliance", "gadget", "countertop", "knife", "dishwasher"],
    "decor": ["decor", "interior", "living room", "bedroom", "bathroom", "wall", "lighting", "styling", "rug", "curtain", "cozy", "furniture"],
    "garden": ["garden", "gardening", "plant", "plants", "patio", "outdoor", "balcony", "backyard", "flower", "herb"],
    "home-office": ["office", "desk", "workspace", "ergonomic", "productivity", "smart home", "monitor", "cable"],
    "pets": ["pet", "pets", "dog", "cat", "pet friendly", "puppy", "kitten"],
}


def _is_relevant(text: str) -> bool:
    """Filters for evergreen, searchable home, decor, kitchen, garden, organization, office, and pet topics."""
    if not text:
        return False

    keywords = [
        "home", "house", "room", "decor", "interior", "living room", "kitchen",
        "bedroom", "bathroom", "closet", "pantry", "organize", "organization",
        "storage", "declutter", "garden", "gardening", "plants", "patio",
        "furniture", "design", "cozy", "desk", "office", "smart home",
        "cleaning", "diy", "makeover", "lighting", "shelf",
        "shelves", "containers", "countertop", "meal prep",
        "backyard", "outdoor", "balcony", "indoor plants", "pets",
        "pet friendly", "dog", "cat", "laundry", "entryway", "small space",
    ]

    exclude = [
        "crypto", "bitcoin", "stocks", "market", "politics", "war", "trump", "biden",
        "movie", "trailer", "gaming", "ps5", "xbox", "celebrity", "gossip", "actor",
        "shooting", "crime", "police", "court", "lawsuit", "football", "nba", "nfl",
    ]

    text_lower = text.lower()
    if any(ex in text_lower for ex in exclude):
        return False
    if any(re.search(pat, text_lower) for pat in _FIRST_PERSON_OR_NEWS_PATTERNS):
        return False
    if len(text.strip()) > 75:
        return False

    return any(kw in text_lower for kw in keywords)


def _clean_topic_phrase(raw: str) -> str:
    t = re.sub(r"\[.*?\]", "", raw or "")
    t = re.sub(r"\(.*?\)", "", t)
    t = t.replace('"', "").replace("'", "")
    return re.sub(r"\s+", " ", t).strip()


def infer_tag_for_topic(text: str) -> str:
    low = (text or "").lower()
    for tag, kws in _TAG_KEYWORDS.items():
        if any(kw in low for kw in kws):
            return tag
    return "home-organization"


def fetch_research_signals() -> list[dict[str, str]]:
    """
    Coleta sinais brutos de pesquisa a partir de Google Trends, RSS e Reddit.
    Não inventa métricas de volume de busca ou dificuldade de palavra-chave.
    """
    signals: list[dict[str, str]] = []

    # 1. Google Trends
    try:
        from pytrends.request import TrendReq

        pytrends = TrendReq(hl="en-US", tz=360, timeout=(10, 25))
        try:
            trending_searches = pytrends.trending_searches(pn="united_states")
            for search in trending_searches[0][:20]:
                if _is_relevant(str(search)):
                    signals.append({
                        "title": _clean_topic_phrase(str(search)),
                        "source": "google_trends",
                        "context": "",
                    })
        except Exception as te:
            LOG.debug("Trending searches fallback: %s", te)
    except Exception as e:
        LOG.warning("Failed to fetch Google Trends: %s. Moving to fallbacks.", e)

    # 2. RSS
    for url in RSS_FEEDS:
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.content, "xml")
                items = soup.find_all("item")
                for item in items[:8]:
                    title = item.title.text if item.title else ""
                    description = item.description.text if item.description else ""
                    cleaned = _clean_topic_phrase(title)
                    if cleaned and (_is_relevant(cleaned) or _is_relevant(description)):
                        signals.append({
                            "title": cleaned,
                            "source": f"rss:{url.split('/')[2]}",
                            "context": _clean_topic_phrase(BeautifulSoup(description, "html.parser").get_text(" ", strip=True))[:220],
                        })
        except Exception as e:
            LOG.debug("Failed to fetch RSS %s: %s", url, e)

    # 3. Reddit
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    for url in REDDIT_URLS:
        try:
            resp = requests.get(url, headers=headers, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                children = data.get("data", {}).get("children", [])
                subreddit = url.split("/r/")[1].split("/")[0] if "/r/" in url else "reddit"
                for child in children:
                    t_data = child.get("data", {})
                    title = t_data.get("title", "")
                    selftext = t_data.get("selftext", "")
                    cleaned = _clean_topic_phrase(title)
                    if cleaned and (_is_relevant(cleaned) or _is_relevant(selftext)):
                        signals.append({
                            "title": cleaned,
                            "source": f"reddit:r/{subreddit}",
                            "context": _clean_topic_phrase(selftext)[:220],
                        })
        except Exception as e:
            LOG.debug("Failed to fetch Reddit %s: %s", url, e)

    deduped: list[dict[str, str]] = []
    seen: set[str] = set()
    for sig in signals:
        t = sig["title"]
        if len(t) > 15 and _is_relevant(t) and t.lower() not in seen:
            seen.add(t.lower())
            deduped.append(sig)
    return deduped


def get_trending_topics() -> list[str]:
    """Fetches trending home and lifestyle topics from Google Trends, RSS, and Reddit."""
    signals = fetch_research_signals()
    unique_topics = [s["title"] for s in signals]
    LOG.info("Gathered %d unique trending topics.", len(unique_topics))
    return unique_topics[:15]


def classify_search_intent(topic_or_keyword: str, tag: str = "") -> str:
    """Classifica a intenção de busca estrutural (comparison, how_to, list, checklist, tips, mistakes, guide, routine)."""
    low = (topic_or_keyword or "").lower()
    if any(w in low for w in ("best ", "vs ", "compare", "comparison", "buying guide", "top ", "worth it", "review")):
        if re.search(r"\b(best|top|worth it|review|vs|compare|comparison|buying guide)\b", low):
            if "best" in low and re.search(r"\b\d+\b", low):
                return "list"
            return "comparison"
    return detect_search_intent(title=topic_or_keyword, topic_name=topic_or_keyword, tag=tag)


def infer_seasonal_relevance(text: str, tag: str = "") -> dict[str, Any]:
    """Determina se o tópico é evergreen ou possui janela sazonal específica."""
    low = (text or "").lower()
    seasonal_map = {
        "winter_holiday": ["christmas", "holiday", "winter", "cozy gifts", "gift", "festive", "fireplace"],
        "spring_refresh": ["spring", "declutter", "deep clean", "closet swap", "seed starting"],
        "summer_outdoor": ["patio", "backyard", "outdoor entertaining", "summer", "balcony", "container gardening"],
        "fall_prep": ["autumn", "fall", "mudroom", "entryway", "blanket", "guest room"],
    }
    matched_seasons: list[str] = []
    for season, markers in seasonal_map.items():
        if any(m in low for m in markers):
            matched_seasons.append(season)

    if matched_seasons:
        return {
            "type": "seasonal_evergreen" if tag in {"garden", "home-organization", "decor"} else "seasonal",
            "seasons": matched_seasons,
            "is_evergreen": True if "winter" not in matched_seasons or "christmas" not in low else False,
        }
    return {
        "type": "evergreen",
        "seasons": ["all-year"],
        "is_evergreen": True,
    }


def _extract_core_tokens(text: str) -> set[str]:
    return {
        w for w in re.findall(r"\b[a-z]{3,}\b", (text or "").lower())
        if w not in _STOPWORDS
    }


def find_matching_published_articles(
    primary_keyword: str,
    search_intent: str,
    tag: str,
    existing_posts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Encontra artigos já publicados que cobrem a mesma keyword ou intenção de busca."""
    kw_tokens = _extract_core_tokens(primary_keyword)
    if not kw_tokens:
        return []

    matches: list[dict[str, Any]] = []
    for post in existing_posts:
        if not isinstance(post, dict):
            continue
        slug = str(post.get("slug") or "").strip()
        title = str(post.get("title") or "").strip()
        post_tag = str(post.get("tag") or "").strip()
        if not slug or not title:
            continue

        post_tokens = _extract_core_tokens(f"{title} {slug.replace('-', ' ')}")
        if not post_tokens:
            continue

        overlap = kw_tokens.intersection(post_tokens)
        kw_coverage = len(overlap) / len(kw_tokens)
        jaccard = len(overlap) / max(len(kw_tokens.union(post_tokens)), 1)

        if kw_coverage >= 0.45 or jaccard >= 0.25 or (post_tag == tag and len(overlap) >= 2):
            post_intent = classify_search_intent(title, post_tag)
            same_intent = post_intent == search_intent
            matches.append({
                "slug": slug,
                "title": title,
                "url": f"/{slug}",
                "tag": post_tag,
                "detected_intent": post_intent,
                "same_intent": same_intent,
                "keyword_coverage": round(kw_coverage, 2),
                "matched_terms": sorted(overlap),
                "satisfies_intent": bool(kw_coverage >= 0.8 or (kw_coverage >= 0.6 and same_intent)),
            })

    matches.sort(key=lambda m: (m["satisfies_intent"], m["keyword_coverage"], m["same_intent"]), reverse=True)
    return matches


def is_intent_satisfied_by_existing(
    topic_or_keyword: str,
    search_intent: str,
    existing_posts: list[dict[str, Any]],
    tag: str = "",
) -> tuple[bool, list[dict[str, Any]]]:
    """Retorna (True, matches) quando algum artigo publicado já satisfaz a mesma intenção de busca."""
    resolved_tag = tag or infer_tag_for_topic(topic_or_keyword)
    matches = find_matching_published_articles(topic_or_keyword, search_intent, resolved_tag, existing_posts)
    satisfied = any(m["satisfies_intent"] for m in matches)
    return satisfied, matches


def _derive_keywords_and_questions(
    topic_name: str,
    tag: str,
    search_intent: str,
    context: str = "",
) -> dict[str, Any]:
    clean_name = _clean_topic_phrase(topic_name)
    primary_kw = clean_name.lower()
    base_kws = AUTHENTIC_US_PINTEREST_KEYWORDS.get(tag, [])

    secondary: list[str] = []
    for kw in base_kws:
        if kw.lower() != primary_kw and kw not in secondary:
            secondary.append(kw)
    if tag.replace("-", " ") not in secondary:
        secondary.append(f"{tag.replace('-', ' ')} ideas")

    long_tails = [
        f"{primary_kw} for small spaces",
        f"practical {primary_kw} on a budget",
        f"step by step {primary_kw} checklist",
        f"modern organic {primary_kw}",
    ]
    if search_intent == "mistakes":
        long_tails.insert(0, f"common {primary_kw} mistakes to avoid")
    elif search_intent == "comparison":
        long_tails.insert(0, f"best {primary_kw} tools and materials")

    questions = [
        f"What is the best way to approach {primary_kw} in a small home?",
        f"How much time or budget does {primary_kw} typically take?",
        f"Which materials or storage solutions work best for {primary_kw}?",
    ]
    if context and "?" in context:
        for sentence in context.split("?"):
            q = sentence.strip()
            if 15 <= len(q) <= 110:
                questions.insert(0, f"{q}?")
                break

    return {
        "primary_keyword": primary_kw,
        "secondary_keywords": secondary[:5],
        "long_tail_opportunities": list(dict.fromkeys(long_tails))[:5],
        "related_questions": list(dict.fromkeys(questions))[:4],
    }


def _identify_content_gaps(
    primary_keyword: str,
    search_intent: str,
    existing_matches: list[dict[str, Any]],
) -> list[str]:
    if not existing_matches:
        return [
            f"Nenhum artigo publicado cobre '{primary_keyword}' — oportunidade inédita de guia pilar ({search_intent})."
        ]

    gaps: list[str] = []
    if not any(m["same_intent"] for m in existing_matches):
        gaps.append(
            f"Existem artigos relacionados, mas nenhum com intenção '{search_intent}' dedicada para '{primary_keyword}'."
        )
    if not any(m["satisfies_intent"] for m in existing_matches):
        gaps.append(
            "Artigos existentes tocam no tema apenas parcialmente; falta um guia focado com passo a passo e FAQ dedicado."
        )
    return gaps


def classify_macro_intent(topic_or_keyword: str, tag: str = "") -> str:
    """Classifica a intenção macro de busca: informational, commercial_investigation, transactional ou navigational."""
    low = f"{topic_or_keyword} {tag}".lower()
    if re.search(r"\b(buy|order|price|coupon|discount|shop|for sale)\b", low):
        return "transactional"
    if re.search(r"\b(best|vs|compare|comparison|review|reviews|buying guide|worth it|picks)\b", low):
        return "commercial_investigation"
    if re.search(r"\b(login|official site|brand portal|homepage)\b", low):
        return "navigational"
    return "informational"


def build_keyword_opportunity(
    topic_name: str,
    tag: str,
    source: str,
    existing_posts: list[dict[str, Any]],
    angle: str = "",
    context: str = "",
) -> dict[str, Any]:
    """Constrói uma entrada estruturada de oportunidade de palavra-chave sem inventar métricas."""
    search_intent = classify_search_intent(f"{topic_name} {angle}".strip(), tag=tag)
    macro_intent = classify_macro_intent(f"{topic_name} {angle}".strip(), tag=tag)
    kw_bundle = _derive_keywords_and_questions(topic_name, tag, search_intent, context=context)
    matches = find_matching_published_articles(
        kw_bundle["primary_keyword"],
        search_intent,
        tag,
        existing_posts,
    )
    intent_satisfied = any(m["satisfies_intent"] for m in matches)
    gaps = _identify_content_gaps(kw_bundle["primary_keyword"], search_intent, matches)
    seasonal = infer_seasonal_relevance(f"{topic_name} {context}", tag=tag)

    slug_key = re.sub(r"[^a-z0-9]+", "-", kw_bundle["primary_keyword"]).strip("-")[:70]
    return {
        "topic_slug": slug_key,
        "topic_name": _clean_topic_phrase(topic_name),
        "tag": tag,
        "source": source,
        "primary_keyword": kw_bundle["primary_keyword"],
        "secondary_keywords": kw_bundle["secondary_keywords"],
        "long_tail_opportunities": kw_bundle["long_tail_opportunities"],
        "search_intent": search_intent,
        "macro_search_intent": macro_intent,
        "related_questions": kw_bundle["related_questions"],
        "seasonal_relevance": seasonal,
        "existing_published_articles": matches,
        "intent_already_satisfied": intent_satisfied,
        "potential_content_gaps": gaps,
        "recommended_action": "SKIP" if intent_satisfied else "CREATE",
    }


def _load_existing_posts(docs_dir: Path) -> list[dict[str, Any]]:
    posts_path = docs_dir / "posts.json"
    if not posts_path.exists():
        return []
    try:
        data = json.loads(posts_path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def build_keyword_opportunities_database(
    repo_root: Path,
    out_path: Path | None = None,
    use_live_sources: bool = True,
    max_age_hours: int = 24,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """
    Constrói ou reutiliza (cache) o banco estruturado `generated/keyword_opportunities.json`.
    Combina o catálogo editorial `TOPICS` com sinais reais de Google Trends, RSS e Reddit.
    """
    target_path = out_path or (repo_root / "generated" / "keyword_opportunities.json")

    if not force_refresh and target_path.exists():
        try:
            cached = json.loads(target_path.read_text(encoding="utf-8"))
            gen_at = cached.get("generated_at")
            if isinstance(cached, dict) and gen_at:
                dt = datetime.fromisoformat(str(gen_at))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if datetime.now(timezone.utc) - dt < timedelta(hours=max_age_hours):
                    return cached
        except Exception:
            pass

    existing_posts = _load_existing_posts(repo_root / "docs")
    opportunities: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()

    for topic in TOPICS:
        entry = build_keyword_opportunity(
            topic_name=topic.name,
            tag=topic.tag,
            source="editorial_catalog",
            existing_posts=existing_posts,
            angle=topic.angle,
        )
        entry["catalog_slug"] = topic.slug
        opportunities.append(entry)
        seen_slugs.add(entry["topic_slug"])

    live_signals: list[dict[str, str]] = []
    if use_live_sources:
        try:
            live_signals = fetch_research_signals()
        except Exception as exc:
            LOG.warning("[KeywordResearch] Falha ao coletar sinais ao vivo (não fatal): %s", exc)

    for sig in live_signals:
        tag = infer_tag_for_topic(f"{sig['title']} {sig.get('context', '')}")
        entry = build_keyword_opportunity(
            topic_name=sig["title"],
            tag=tag,
            source=sig["source"],
            existing_posts=existing_posts,
            context=sig.get("context", ""),
        )
        if entry["topic_slug"] not in seen_slugs:
            opportunities.append(entry)
            seen_slugs.add(entry["topic_slug"])

    # Integra sinais reais do Google Search Console (se configurado e com status == 'ok')
    gsc_used = False
    gsc_path = repo_root / "generated" / "google_search_performance.json"
    if gsc_path.exists():
        try:
            gsc_data = json.loads(gsc_path.read_text(encoding="utf-8"))
            if isinstance(gsc_data, dict) and gsc_data.get("status") == "ok":
                gsc_used = True
                gsc_insights = gsc_data.get("insights") or {}
                for row in (gsc_insights.get("ranking_improvement_opportunities") or [])[:15]:
                    query_str = _clean_topic_phrase(str(row.get("query") or ""))
                    if not query_str or not _is_relevant(query_str):
                        continue
                    tag = infer_tag_for_topic(query_str)
                    entry = build_keyword_opportunity(
                        topic_name=query_str.title(),
                        tag=tag,
                        source="google_search_console",
                        existing_posts=existing_posts,
                        context=f"GSC position={row.get('position')} impressions={row.get('impressions')}",
                    )
                    if entry["intent_already_satisfied"]:
                        entry["recommended_action"] = "UPDATE"
                    if entry["topic_slug"] not in seen_slugs:
                        opportunities.append(entry)
                        seen_slugs.add(entry["topic_slug"])
        except Exception as exc:
            LOG.debug("[KeywordResearch] Falha ao ler sinais GSC: %s", exc)

    by_intent: dict[str, int] = {}
    for opp in opportunities:
        intent = opp["search_intent"]
        by_intent[intent] = by_intent.get(intent, 0) + 1

    sources_used = ["editorial_catalog"]
    if use_live_sources:
        sources_used.extend(["google_trends", "rss", "reddit"])
    if gsc_used:
        sources_used.append("google_search_console")

    db = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources_used": sources_used,
        "note": "No fabricated search volume, keyword difficulty, or ranking metrics are included.",
        "summary": {
            "total_opportunities": len(opportunities),
            "open_opportunities": sum(1 for o in opportunities if not o["intent_already_satisfied"]),
            "already_satisfied_count": sum(1 for o in opportunities if o["intent_already_satisfied"]),
            "by_intent": by_intent,
        },
        "opportunities": opportunities,
    }

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(db, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("[KeywordResearch] Banco salvo em %s (%d oportunidades)", target_path, len(opportunities))
    return db


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    repo_root = Path(__file__).resolve().parents[2]
    db = build_keyword_opportunities_database(repo_root=repo_root, use_live_sources=True, force_refresh=True)
    print(json.dumps(db["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
