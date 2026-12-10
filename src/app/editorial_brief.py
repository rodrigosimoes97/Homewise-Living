from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from .editorial_audit import extract_promised_item_count
from .gemini_client import GeminiClient
from .topics import Topic
from .trend_research import (
    classify_search_intent,
    find_matching_published_articles,
    infer_tag_for_topic,
)

LOG = logging.getLogger(__name__)

MACRO_SEARCH_INTENTS = (
    "informational",
    "commercial_investigation",
    "transactional",
    "navigational",
)

ARTICLE_TYPES: dict[str, dict[str, Any]] = {
    "quick_practical_guide": {
        "label": "Quick Practical Guide",
        "min_words": 700,
        "max_words": 1000,
        "target_words": 850,
    },
    "ideas_and_inspiration": {
        "label": "Ideas and Inspiration",
        "min_words": 900,
        "max_words": 1400,
        "target_words": 1150,
    },
    "detailed_how_to_guide": {
        "label": "Detailed How-To Guide",
        "min_words": 1200,
        "max_words": 1800,
        "target_words": 1450,
    },
    "comprehensive_guide": {
        "label": "Comprehensive Guide",
        "min_words": 1500,
        "max_words": 2300,
        "target_words": 1800,
    },
    "product_buying_guide": {
        "label": "Product Buying Guide",
        "min_words": 1200,
        "max_words": 2000,
        "target_words": 1500,
    },
}

_AWKWARD_TITLE_PATTERNS = (
    re.compile(r"^\s*stop overcomplicating\b", re.IGNORECASE),
    re.compile(r"^\s*struggling with\b", re.IGNORECASE),
    re.compile(r"\b(zendaya|tom holland|celebrity|million home|gossip)\b", re.IGNORECASE),
    re.compile(r"\b(cyber monday|black friday|prime day)\b", re.IGNORECASE),
    re.compile(r"\b(i|my|me|she|he|her|his)\b", re.IGNORECASE),
)

_GENERIC_HEADING_TITLES = {
    "introduction",
    "overview",
    "tips",
    "ideas",
    "solutions",
    "details",
    "conclusion",
    "final thoughts",
    "summary",
    "things to know",
    "what to do",
}

BRIEF_REQUIRED_FIELDS = (
    "topic_name",
    "primary_keyword",
    "secondary_keywords",
    "search_intent",
    "article_type",
    "target_audience",
    "reader_problem",
    "promised_outcome",
    "title",
    "title_promise",
    "must_cover",
    "must_avoid",
    "related_questions",
    "article_outline",
    "suggested_word_range",
    "source_requirements",
    "commercial_relevance",
)

BRIEF_PROMPT = """\
You are the Managing SEO Editor for Homewise Living (US home, organization, kitchen, decor, garden, home-office, and pet-friendly living).
Create a focused, evidence-grounded Editorial Brief BEFORE the article is written.
Return strict JSON only (no markdown, no code fences) with these keys:
primary_keyword, secondary_keywords, search_intent, article_type, target_audience, reader_problem, promised_outcome, title, title_promise, must_cover, must_avoid, related_questions, article_outline

CRITICAL RULES:
1. Separate these three concepts strictly:
   - topic_name (general subject): {topic_name}
   - primary_keyword (exact realistic US search query, 2-6 words)
   - title (specific editorial promise, 40-70 chars, natural US English, evergreen, NO first-person I/my, NO 'Stop Overcomplicating', NO clickbait)
2. search_intent MUST be one of: informational, commercial_investigation, transactional, navigational.
3. article_type MUST be one of: quick_practical_guide, ideas_and_inspiration, detailed_how_to_guide, comprehensive_guide, product_buying_guide.
4. Ground everything in the provided inputs. NEVER invent search volume, keyword difficulty, trends, statistics, or competitor claims.
5. If title includes a specific number (e.g., "7 Ideas", "5 Steps"), article_outline MUST contain that exact number of distinct H2 item sections (plus practical context/conclusion).
6. Every H2/H3 in article_outline must directly answer the reader's search intent and fit the Modern Organic Living philosophy.
7. mode={mode}. If mode=info, commercial framing must be purely informational. If mode=offer, focus on solving the problem first and naturally fitting verified offer '{offer_name}'.

Context inputs:
- topic_name: {topic_name}
- angle: {angle}
- tag: {tag}
- title_hint: {title_hint}
- mode: {mode}
- offer_name: {offer_name}
- keyword_opportunity_json: {kw_context}
- gsc_signals_json: {gsc_context}
"""


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def map_macro_search_intent(
    topic_or_title: str,
    tag: str = "",
    mode: str = "info",
    structural_intent: str | None = None,
) -> str:
    """Mapeia consulta/título para uma das 4 intenções macro de SEO."""
    low = f"{topic_or_title} {tag}".lower()
    if re.search(r"\b(buy|order|price|coupon|discount|shop|for sale)\b", low):
        return "transactional"
    if re.search(r"\b(best|vs|compare|comparison|review|reviews|buying guide|top \d+|worth it|picks)\b", low) or mode == "offer":
        return "commercial_investigation"
    if re.search(r"\b(login|official site|brand portal|homepage)\b", low):
        return "navigational"
    if structural_intent == "comparison":
        return "commercial_investigation"
    return "informational"


def infer_article_type(
    title: str,
    macro_intent: str,
    structural_intent: str,
    mode: str = "info",
) -> str:
    """Seleciona o tipo editorial conforme a intenção e o formato do título."""
    low = (title or "").lower()
    if mode == "offer" or macro_intent in {"commercial_investigation", "transactional"} or structural_intent == "comparison":
        if any(w in low for w in ("best ", "buying guide", "compare", "vs ", "picks", "essentials", "tools")):
            return "product_buying_guide"
    if re.search(r"\b(complete|comprehensive|room-by-room|step-by-step system|blueprint|makeover)\b", low):
        return "comprehensive_guide"
    if structural_intent in {"how_to", "checklist", "routine"} or low.startswith("how to "):
        return "detailed_how_to_guide"
    if structural_intent == "list" or extract_promised_item_count(title) is not None or "ideas" in low:
        return "ideas_and_inspiration"
    if re.search(r"\b(quick|15-minute|weekend|simple|easy)\b", low):
        return "quick_practical_guide"
    return "detailed_how_to_guide" if structural_intent == "guide" else "ideas_and_inspiration"


def load_keyword_opportunity_for_topic(
    repo_root: Path | None,
    topic_name: str,
    tag: str = "",
) -> dict[str, Any] | None:
    """Carrega dados reais de keyword_opportunities.json quando disponíveis."""
    if not repo_root:
        return None
    kw_path = repo_root / "generated" / "keyword_opportunities.json"
    if not kw_path.exists():
        return None
    try:
        payload = json.loads(kw_path.read_text(encoding="utf-8"))
        opps = payload.get("opportunities", []) if isinstance(payload, dict) else []
    except Exception:
        return None

    topic_low = _normalize_whitespace(topic_name).lower()
    topic_tokens = {w for w in re.findall(r"\b[a-z]{3,}\b", topic_low)}
    best_match: dict[str, Any] | None = None
    best_score = 0
    for opp in opps:
        if not isinstance(opp, dict):
            continue
        opp_name = str(opp.get("topic_name") or "").lower()
        opp_kw = str(opp.get("primary_keyword") or "").lower()
        if opp_name == topic_low or opp_kw == topic_low:
            return opp
        opp_tokens = {w for w in re.findall(r"\b[a-z]{3,}\b", f"{opp_name} {opp_kw}")}
        overlap = len(topic_tokens & opp_tokens)
        if tag and opp.get("tag") == tag:
            overlap += 1
        if overlap > best_score and overlap >= 2:
            best_score = overlap
            best_match = opp
    return best_match


def load_gsc_signals_for_topic(
    repo_root: Path | None,
    topic_name: str,
    primary_keyword: str = "",
) -> dict[str, Any]:
    """Lê sinais reais do Google Search Console se configurados e com status == 'ok'."""
    empty = {"available": False, "matching_queries": [], "matching_pages": [], "update_opportunities": []}
    if not repo_root:
        return empty
    gsc_path = repo_root / "generated" / "google_search_performance.json"
    if not gsc_path.exists():
        return empty
    try:
        data = json.loads(gsc_path.read_text(encoding="utf-8"))
    except Exception:
        return empty

    if not isinstance(data, dict) or data.get("status") != "ok":
        return empty

    tokens = {
        w for w in re.findall(r"\b[a-z]{4,}\b", f"{topic_name} {primary_keyword}".lower())
        if w not in {"home", "ideas", "tips", "guide", "best", "smart", "simple"}
    }
    if not tokens:
        return {"available": True, "matching_queries": [], "matching_pages": [], "update_opportunities": []}

    insights = data.get("insights") or {}
    matching_queries = [
        q for q in (data.get("queries") or [])
        if any(tok in str(q.get("query") or "").lower() for tok in tokens)
    ][:8]
    matching_pages = [
        p for p in (data.get("pages") or [])
        if any(tok in str(p.get("page") or "").lower() for tok in tokens)
    ][:5]
    update_opps: list[dict[str, Any]] = []
    for bucket_name in (
        "high_impression_low_ctr_articles",
        "visibility_losing_articles",
        "ranking_improvement_opportunities",
    ):
        for item in (insights.get(bucket_name) or []):
            text = f"{item.get('page', '')} {item.get('query', '')}".lower()
            if any(tok in text for tok in tokens):
                update_opps.append({"signal": bucket_name, **item})

    return {
        "available": True,
        "matching_queries": matching_queries,
        "matching_pages": matching_pages,
        "update_opportunities": update_opps[:8],
    }


def decide_editorial_action(
    topic_name: str,
    primary_keyword: str,
    search_intent: str,
    tag: str,
    existing_posts: list[dict[str, Any]],
    gsc_signals: dict[str, Any] | None = None,
    keyword_opportunity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Decide antes da geração se a melhor ação editorial é CREATE, UPDATE ou SKIP.
    Evita canibalização quando uma URL publicada já satisfaz a mesma intenção.
    """
    clean_topic = _normalize_whitespace(topic_name)
    if not clean_topic or len(clean_topic) < 4:
        return {
            "action": "SKIP",
            "reason": "Tópico vazio ou sem oportunidade editorial suficiente.",
            "existing_matches": [],
        }

    for pat in _AWKWARD_TITLE_PATTERNS[:4]:
        if pat.search(clean_topic):
            return {
                "action": "SKIP",
                "reason": "Tópico incompatível com o posicionamento evergreen do site.",
                "existing_matches": [],
            }

    structural_intent = classify_search_intent(primary_keyword or clean_topic, tag=tag)
    matches = find_matching_published_articles(
        primary_keyword=primary_keyword or clean_topic,
        search_intent=structural_intent,
        tag=tag,
        existing_posts=existing_posts or [],
    )
    satisfied_matches = [m for m in matches if m.get("satisfies_intent")]
    strong_same_intent = [
        m for m in matches
        if m.get("same_intent") and float(m.get("keyword_coverage", 0.0)) >= 0.6
    ]

    gsc_opps = (gsc_signals or {}).get("update_opportunities") or []
    if (satisfied_matches or strong_same_intent) and gsc_opps:
        target = (satisfied_matches or strong_same_intent)[0]
        return {
            "action": "UPDATE",
            "reason": (
                f"Artigo existente '{target['slug']}' já cobre a intenção e apresenta oportunidade no GSC "
                f"({gsc_opps[0].get('signal')}). Recomenda-se atualizar o artigo existente em vez de criar URL concorrente."
            ),
            "target_slug": target["slug"],
            "existing_matches": matches[:3],
        }

    if satisfied_matches:
        target = satisfied_matches[0]
        return {
            "action": "SKIP",
            "reason": (
                f"Intenção '{search_intent}' para '{primary_keyword}' já satisfeita por '{target['slug']}' "
                f"(cobertura {target['keyword_coverage']})."
            ),
            "target_slug": target["slug"],
            "existing_matches": matches[:3],
        }

    if keyword_opportunity and keyword_opportunity.get("intent_already_satisfied"):
        return {
            "action": "SKIP",
            "reason": "keyword_opportunities.json indica que a intenção de busca já está coberta por artigo publicado.",
            "existing_matches": keyword_opportunity.get("existing_published_articles", [])[:3],
        }

    return {
        "action": "CREATE",
        "reason": f"Nova oportunidade editorial para '{primary_keyword}' ({search_intent}) sem canibalização.",
        "existing_matches": matches[:3],
    }


def _extract_title_promise(title: str, primary_keyword: str, promised_outcome: str) -> dict[str, Any]:
    low = (title or "").lower()
    promised_count = extract_promised_item_count(title)

    constraints: list[str] = []
    constraint_map = {
        "small spaces": r"\b(small|tiny|compact|narrow|apartment|studio)\b",
        "budget friendly": r"\b(budget|affordable|cheap|low-cost|under \$)\b",
        "renter friendly": r"\b(renter|rental|no-drill|damage-free)\b",
        "beginner friendly": r"\b(beginner|beginners|easy|starter|first-time)\b",
        "pet safe": r"\b(pet-safe|pet safe|pet-friendly|dog|cat)\b",
        "weekend project": r"\b(weekend|15-minute|quick|fast)\b",
    }
    for label, pat in constraint_map.items():
        if re.search(pat, low):
            constraints.append(label)

    room_match = re.findall(
        r"\b(kitchen|pantry|closet|bedroom|bathroom|living room|garage|entryway|laundry|patio|balcony|backyard|home office|desk|garden)\b",
        low,
    )
    return {
        "exact_title": title,
        "promised_count": promised_count,
        "core_subject": primary_keyword,
        "audience_constraints": constraints,
        "target_spaces": list(dict.fromkeys(room_match)),
        "expected_deliverable": promised_outcome,
    }


def _build_default_outline(
    title: str,
    primary_keyword: str,
    topic_name: str,
    structural_intent: str,
    promised_count: int | None,
    tag: str,
) -> list[dict[str, Any]]:
    subject = primary_keyword.title() if primary_keyword else topic_name
    outline: list[dict[str, Any]] = []

    if promised_count is not None and 2 <= promised_count <= 25:
        for idx in range(1, promised_count + 1):
            outline.append({
                "heading_level": "h2",
                "heading": f"{idx}. Distinct Practical Solution #{idx} for {subject}",
                "purpose": f"Deliver item {idx} of {promised_count}: why it works, materials/dimensions, and how to implement it.",
            })
    elif structural_intent in {"how_to", "checklist", "routine"}:
        steps = [
            f"Assess Your Space and Core {subject} Needs",
            f"Materials, Dimensions, and Tools Needed for {subject}",
            f"Step-by-Step {subject} Implementation Plan",
            f"Small-Space, Budget, and Layout Alternatives",
            f"Everyday Maintenance and Common {subject} Mistakes to Avoid",
        ]
        for s in steps:
            outline.append({"heading_level": "h2", "heading": s, "purpose": f"Directly satisfy {structural_intent} intent for {primary_keyword}."})
    elif structural_intent == "comparison":
        sections = [
            f"Key Selection Criteria Before Choosing {subject}",
            f"Comparing Materials, Sizing, and Durability for {subject}",
            f"Best {subject} Setups by Space Size and Budget",
            f"Limitations, Trade-Offs, and Practical Alternatives",
        ]
        for s in sections:
            outline.append({"heading_level": "h2", "heading": s, "purpose": "Support informed commercial investigation without invented claims."})
    else:
        sections = [
            f"Why Thoughtful {subject} Matters in Everyday Homes",
            f"Core Functional Principles and Spatial Zoning for {subject}",
            f"Materials, Measurements, and Practical Setup Ideas",
            f"Adapting {subject} to Different Budgets and Room Constraints",
            f"Maintaining Lasting Order Without Daily Overwhelm",
        ]
        for s in sections:
            outline.append({"heading_level": "h2", "heading": s, "purpose": f"Provide concrete, actionable {tag.replace('-', ' ')} guidance."})

    return outline


def build_editorial_brief(
    topic: Topic,
    title_hint: str,
    mode: str = "info",
    offer: dict[str, Any] | None = None,
    repo_root: Path | None = None,
    existing_posts: list[dict[str, Any]] | None = None,
    client: GeminiClient | None = None,
) -> dict[str, Any]:
    """
    Gera o Editorial Brief estruturado antes da escrita do artigo.
    Usa dados reais de keyword_opportunities.json e GSC quando disponíveis;
    usa Gemini opcionalmente para refinar o brief sem inventar métricas externas.
    """
    tag = topic.tag or infer_tag_for_topic(topic.name)
    kw_opp = load_keyword_opportunity_for_topic(repo_root, topic.name, tag=tag)

    raw_primary_kw = (
        str(kw_opp.get("primary_keyword") or "").strip()
        if kw_opp
        else _normalize_whitespace(topic.name).lower()
    )
    if not raw_primary_kw:
        raw_primary_kw = _normalize_whitespace(topic.name).lower()

    structural_intent = classify_search_intent(f"{title_hint} {raw_primary_kw}", tag=tag)
    macro_intent = map_macro_search_intent(
        f"{title_hint} {raw_primary_kw}",
        tag=tag,
        mode=mode,
        structural_intent=structural_intent,
    )

    candidate_title = _normalize_whitespace(title_hint) or f"Practical {topic.name} Guide for Everyday Homes"
    for pat in _AWKWARD_TITLE_PATTERNS:
        if pat.search(candidate_title):
            candidate_title = f"Practical {topic.name} Solutions for Modern Homes"
            break

    gsc_signals = load_gsc_signals_for_topic(repo_root, topic.name, raw_primary_kw)

    secondary_keywords = list(kw_opp.get("secondary_keywords") or []) if kw_opp else []
    for lt in (kw_opp.get("long_tail_opportunities") or []) if kw_opp else []:
        if lt not in secondary_keywords and len(secondary_keywords) < 6:
            secondary_keywords.append(lt)
    if not secondary_keywords:
        tag_phrase = tag.replace("-", " ")
        secondary_keywords = [
            f"{raw_primary_kw} ideas",
            f"{raw_primary_kw} for small spaces",
            f"practical {tag_phrase} solutions",
        ]

    related_questions = list(kw_opp.get("related_questions") or []) if kw_opp else []
    if len(related_questions) < 3:
        related_questions.extend([
            f"How do you plan {raw_primary_kw} in a small or shared space?",
            f"What materials or dimensions work best for {raw_primary_kw}?",
            f"What common mistakes should you avoid with {raw_primary_kw}?",
        ])
    related_questions = list(dict.fromkeys(related_questions))[:5]

    article_type = infer_article_type(candidate_title, macro_intent, structural_intent, mode=mode)
    type_spec = ARTICLE_TYPES[article_type]

    promised_count = extract_promised_item_count(candidate_title)
    if promised_count and promised_count > 20:
        # Evita promessas numéricas irrealistas em geração única
        candidate_title = re.sub(rf"\b{promised_count}\b", "7", candidate_title, count=1)
        promised_count = 7

    reader_problem = (
        f"Readers searching for '{raw_primary_kw}' struggle with clutter, poor space utilization, "
        f"or unclear setup steps when adapting {topic.name.lower()} to real everyday homes."
    )
    promised_outcome = (
        f"A clear, actionable plan to achieve {candidate_title.lower()} with realistic dimensions, "
        f"materials, budget options, and step-by-step execution."
    )

    must_cover = [
        f"Immediate answer to the primary search query '{raw_primary_kw}' in the opening paragraph",
        f"Why each recommended {topic.name.lower()} solution works functionally and spatially",
        "Step-by-step implementation with realistic measurements, tools, or material specs",
        "Limitations, safety/material compatibility notes, and budget/small-space alternatives",
    ]
    if promised_count is not None:
        must_cover.insert(0, f"Deliver all {promised_count} distinct items promised in the title without padding or merging")
    if mode == "offer" and offer:
        must_cover.append(
            f"Explain reader benefit before introducing verified product '{offer.get('name', '')}' with FTC disclosure"
        )

    must_avoid = [
        "Generic lifestyle filler or advice that could apply to any unrelated room",
        "Invented expert quotes, fake first-person anecdotes, fabricated statistics, or unverified product prices/ratings",
        "Keyword stuffing or artificial repetition of the primary keyword",
        "Unsafe household recommendations (e.g., storing chemicals in food/beverage containers, mixing incompatible cleaners, ignoring pet/child/electrical safety)",
        "Repeating the same recommendation across multiple headings",
    ]
    if mode == "info":
        must_avoid.append("Any affiliate links, product pitches, or FTC affiliate disclosure text")

    outline = _build_default_outline(
        title=candidate_title,
        primary_keyword=raw_primary_kw,
        topic_name=topic.name,
        structural_intent=structural_intent,
        promised_count=promised_count,
        tag=tag,
    )

    commercial_relevance = {
        "mode": mode,
        "allow_affiliate": bool(mode == "offer" and offer),
        "classification": "Commercial investigation" if mode == "offer" else "Informational",
        "verified_offer_id": (offer or {}).get("product_id") if mode == "offer" else None,
        "verified_offer_name": (offer or {}).get("name") if mode == "offer" else None,
        "verified_offer_link": (offer or {}).get("link") if mode == "offer" else None,
        "editorial_priority": "Editorial usefulness must remain primary; product recommendations stay secondary.",
    }

    source_requirements = [
        "Do NOT invent external URLs, study findings, percentages, expert credentials, or product specifications.",
        "Use reputable US home & lifestyle authorities (The Spruce, Architectural Digest, Better Homes & Gardens, Bob Vila, HGTV, Good Housekeeping) via accurate topic/search URLs rather than bare homepages.",
        "For <blockquote>, write an original, practical editorial insight rather than an invented expert quotation.",
    ]

    brief: dict[str, Any] = {
        "topic_name": topic.name,
        "topic_slug": topic.slug,
        "tag": tag,
        "primary_keyword": raw_primary_kw,
        "secondary_keywords": secondary_keywords[:6],
        "search_intent": macro_intent,
        "editorial_format_intent": structural_intent,
        "article_type": article_type,
        "target_audience": "US homeowners, renters, and apartment dwellers seeking practical, Modern Organic Living home solutions",
        "reader_problem": reader_problem,
        "promised_outcome": promised_outcome,
        "title": candidate_title,
        "title_promise": _extract_title_promise(candidate_title, raw_primary_kw, promised_outcome),
        "must_cover": must_cover,
        "must_avoid": must_avoid,
        "related_questions": related_questions,
        "article_outline": outline,
        "suggested_word_range": {
            "min": type_spec["min_words"],
            "max": type_spec["max_words"],
            "target": type_spec["target_words"],
            "technical_fallback_min": 600,
        },
        "source_requirements": source_requirements,
        "commercial_relevance": commercial_relevance,
        "evidence_grounding": {
            "keyword_opportunity_used": bool(kw_opp),
            "gsc_data_available": bool(gsc_signals.get("available")),
            "gsc_matching_queries_count": len(gsc_signals.get("matching_queries") or []),
            "no_fabricated_metrics": True,
        },
    }

    # Refinamento semântico opcional via Gemini (quando client é fornecido)
    if client is not None:
        try:
            llm_brief = client.generate_json(
                BRIEF_PROMPT.format(
                    topic_name=topic.name,
                    angle=topic.angle,
                    tag=tag,
                    title_hint=candidate_title,
                    mode=mode,
                    offer_name=(offer or {}).get("name", ""),
                    kw_context=json.dumps(kw_opp or {}, ensure_ascii=False)[:1200],
                    gsc_context=json.dumps(gsc_signals, ensure_ascii=False)[:900],
                ),
                max_output_tokens=1600,
            )
            if isinstance(llm_brief, dict):
                _merge_llm_brief_safely(brief, llm_brief, mode=mode)
        except Exception as exc:
            LOG.warning("[EditorialBrief] Fallback determinístico ativado (Gemini indisponível): %s", exc)

    action_decision = decide_editorial_action(
        topic_name=brief["topic_name"],
        primary_keyword=brief["primary_keyword"],
        search_intent=brief["search_intent"],
        tag=tag,
        existing_posts=existing_posts or [],
        gsc_signals=gsc_signals,
        keyword_opportunity=kw_opp,
    )
    brief["editorial_action"] = action_decision
    return brief


def _merge_llm_brief_safely(
    brief: dict[str, Any],
    llm_brief: dict[str, Any],
    mode: str,
) -> None:
    """Mescla enriquecimentos do Gemini preservando restrições determinísticas e schema."""
    pk = _normalize_whitespace(str(llm_brief.get("primary_keyword") or "")).lower()
    if pk and 2 <= len(pk.split()) <= 7:
        brief["primary_keyword"] = pk

    sec = llm_brief.get("secondary_keywords")
    if isinstance(sec, list):
        clean_sec = [_normalize_whitespace(str(x)).lower() for x in sec if _normalize_whitespace(str(x))]
        if clean_sec:
            brief["secondary_keywords"] = list(dict.fromkeys(clean_sec))[:6]

    si = _normalize_whitespace(str(llm_brief.get("search_intent") or "")).lower()
    if si in MACRO_SEARCH_INTENTS:
        if mode == "info" and si == "transactional":
            pass
        else:
            brief["search_intent"] = si

    at = _normalize_whitespace(str(llm_brief.get("article_type") or "")).lower()
    if at in ARTICLE_TYPES:
        brief["article_type"] = at
        spec = ARTICLE_TYPES[at]
        brief["suggested_word_range"] = {
            "min": spec["min_words"],
            "max": spec["max_words"],
            "target": spec["target_words"],
            "technical_fallback_min": 600,
        }

    for text_field in ("target_audience", "reader_problem", "promised_outcome"):
        val = _normalize_whitespace(str(llm_brief.get(text_field) or ""))
        if len(val) >= 20:
            brief[text_field] = val

    llm_title = _normalize_whitespace(str(llm_brief.get("title") or ""))
    if 35 <= len(llm_title) <= 75 and not any(p.search(llm_title) for p in _AWKWARD_TITLE_PATTERNS):
        brief["title"] = llm_title
        brief["title_promise"] = _extract_title_promise(
            llm_title, brief["primary_keyword"], brief["promised_outcome"]
        )

    for list_field, limit in (("must_cover", 6), ("must_avoid", 6), ("related_questions", 5)):
        raw_list = llm_brief.get(list_field)
        if isinstance(raw_list, list):
            cleaned = [_normalize_whitespace(str(x)) for x in raw_list if len(_normalize_whitespace(str(x))) >= 10]
            if cleaned:
                if list_field == "must_avoid":
                    brief[list_field] = list(dict.fromkeys(brief[list_field] + cleaned))[:8]
                else:
                    brief[list_field] = list(dict.fromkeys(cleaned))[:limit]

    raw_outline = llm_brief.get("article_outline")
    if isinstance(raw_outline, list) and len(raw_outline) >= 3:
        normalized_outline: list[dict[str, Any]] = []
        for item in raw_outline[:20]:
            if isinstance(item, dict) and _normalize_whitespace(str(item.get("heading") or "")):
                normalized_outline.append({
                    "heading_level": str(item.get("heading_level") or "h2").lower() if str(item.get("heading_level") or "").lower() in {"h2", "h3"} else "h2",
                    "heading": _normalize_whitespace(str(item.get("heading"))),
                    "purpose": _normalize_whitespace(str(item.get("purpose") or "")),
                })
            elif isinstance(item, str) and _normalize_whitespace(item):
                normalized_outline.append({
                    "heading_level": "h2",
                    "heading": _normalize_whitespace(item),
                    "purpose": "",
                })
        promised = extract_promised_item_count(brief["title"])
        h2_count = sum(1 for o in normalized_outline if o["heading_level"] == "h2")
        if len(normalized_outline) >= 3 and (promised is None or h2_count >= promised):
            brief["article_outline"] = normalized_outline


def validate_editorial_brief(brief: dict[str, Any]) -> tuple[bool, list[str]]:
    """Valida título, escopo, campos obrigatórios e estrutura do outline antes da geração."""
    issues: list[str] = []
    if not isinstance(brief, dict):
        return False, ["Editorial brief não é um dicionário válido."]

    for field in BRIEF_REQUIRED_FIELDS:
        if field not in brief or brief[field] is None or brief[field] == "":
            issues.append(f"Campo obrigatório ausente no Editorial Brief: {field}")

    title = _normalize_whitespace(str(brief.get("title") or ""))
    if len(title) < 25 or len(title) > 85:
        issues.append(f"Título fora da faixa editorial recomendada ({len(title)} caracteres).")

    for pat in _AWKWARD_TITLE_PATTERNS:
        if pat.search(title):
            issues.append("Título usa padrão artificial, notícia de celebridade ou 1ª/3ª pessoa.")
            break

    search_intent = str(brief.get("search_intent") or "").lower()
    if search_intent not in MACRO_SEARCH_INTENTS:
        issues.append(f"search_intent inválido: '{search_intent}'.")

    outline = brief.get("article_outline")
    if not isinstance(outline, list) or len(outline) < 3:
        issues.append("article_outline deve conter pelo menos 3 seções estruturadas.")
    else:
        for sec in outline:
            h_text = _normalize_whitespace(str((sec or {}).get("heading") or "")).lower()
            if h_text in _GENERIC_HEADING_TITLES:
                issues.append(f"Subtítulo genérico detectado no outline: '{h_text}'.")

        promised = extract_promised_item_count(title)
        if promised is not None and len(outline) < promised:
            issues.append(
                f"Outline possui apenas {len(outline)} seções para um título que promete {promised} itens."
            )

    comm = brief.get("commercial_relevance") or {}
    if comm.get("mode") == "info" and comm.get("allow_affiliate"):
        issues.append("Modo 'info' não pode permitir links de afiliado no Editorial Brief.")

    return len(issues) == 0, issues
