from __future__ import annotations

import logging
import re
from typing import Any

from bs4 import BeautifulSoup

from .editorial_audit import (
    _AI_CLICHE_PATTERNS,
    _EXCLUDED_HEADING_KEYWORDS,
    _detect_repetitive_phrases,
    extract_promised_item_count,
    validate_numerical_promise,
)
from .gemini_client import GeminiClient

LOG = logging.getLogger(__name__)

_GENERIC_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "for", "with", "this", "that", "your",
    "from", "how", "what", "why", "when", "which", "best", "smart", "simple",
    "easy", "practical", "modern", "organic", "ideas", "tips", "ways", "guide",
    "home", "homes", "living", "space", "spaces", "room", "rooms", "make",
    "every", "everyday", "real", "actually", "worth", "budget", "today",
    "weekend", "things", "steps", "solutions", "setup", "style", "styling",
}

_GENERIC_HEADINGS = {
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
    "more tips",
    "additional ideas",
}

_SMALL_SPACE_MARKERS = re.compile(
    r"\b(small|tiny|compact|narrow|apartment|studio|tight|cramped)\b",
    re.IGNORECASE,
)
_LARGE_SPACE_MARKERS = re.compile(
    r"\b(large room|large rooms|spacious mansion|grand foyer|oversized living|sprawling|estate|ballroom|expansive dining hall|huge room)\b",
    re.IGNORECASE,
)

_UNSAFE_HOUSEHOLD_PATTERNS = [
    (
        re.compile(
            r"\b(?:store|pour|keep|transfer|decant)\b[^.]{0,60}\b(?:bleach|cleaner|cleaning solution|detergent|pesticide|solvent|ammonia|chemical)\b[^.]{0,60}\b(?:water bottle|soda bottle|juice bottle|food container|beverage container|drink bottle|milk jug)\b",
            re.IGNORECASE,
        ),
        "Unsafe household recommendation: storing cleaning chemicals in food or beverage containers.",
    ),
    (
        re.compile(
            r"\b(?:mix|combine)\b[^.]{0,40}\bbleach\b[^.]{0,40}\b(?:ammonia|vinegar|rubbing alcohol)\b",
            re.IGNORECASE,
        ),
        "Unsafe household recommendation: mixing bleach with ammonia, vinegar, or alcohol creates toxic fumes.",
    ),
    (
        re.compile(
            r"\b(?:lilies|lily|sago palm|oleander|azalea|philodendron|pothos|dieffenbachia)\b[^.]{0,80}\b(?:pet[- ]safe|safe for cats|safe for dogs|non[- ]toxic to pets)\b",
            re.IGNORECASE,
        ),
        "Unsafe pet recommendation: plant listed as pet-safe is actually toxic to cats or dogs.",
    ),
]

_FABRICATED_QUOTE_PATTERNS = [
    (
        re.compile(r"\b(?:Dr\.|Professor|Prof\.)\s+[A-Z][a-z]+\s+[A-Z][a-z]+\s+(?:says|explains|notes|recommends)\b"),
        "Possible invented named expert attribution without verifiable source.",
    ),
    (
        re.compile(r"\b(?:a\s+(?:\d{4}\s+)?study\s+(?:at|by|from)\s+[A-Z][A-Za-z\s]+University|researchers\s+at\s+[A-Z][A-Za-z\s]+\s+found\s+that\s+\d+%)\b"),
        "Possible fabricated research study or unverified statistic.",
    ),
    (
        re.compile(r"\b\d+(?:\.\d+)?\s*(?:out of 5|stars)\s*(?:from|across|with)\s*[\d,]+\s*(?:reviews|ratings)\b", re.IGNORECASE),
        "Unverified review count or star rating claim.",
    ),
]

_HOWTO_ACTION_MARKERS = re.compile(
    r"\b(step|measure|install|mount|place|position|arrange|group|sort|label|anchor|attach|secure|wipe|clean|drill|hang|fold|stack|use|start by|first|next|then)\b",
    re.IGNORECASE,
)

_PRACTICAL_DETAIL_MARKERS = re.compile(
    r"\b(\d+\s*(?:inch|inches|in|ft|foot|feet|cm|mm|minutes|min|hours|oz|lbs)|wood|linen|cotton|oak|bamboo|acrylic|steel|brass|ceramic|rattan|canvas|bracket|screw|anchor|tape measure|level|hook|bin|tray|divider)\b",
    re.IGNORECASE,
)

_WHY_HOW_MARKERS = re.compile(
    r"\b(because|so that|prevents|helps you|allows|reduces|improves|keeps|avoids|instead of|limitation|alternative|trade-?off|careful|avoid|budget|small-space|renter)\b",
    re.IGNORECASE,
)

_SEMANTIC_AUDIT_PROMPT = """\
You are the Senior Editorial Quality Auditor for Homewise Living.
Evaluate whether the generated article strictly fulfills its title, search intent, and Editorial Brief.
Return strict JSON only with these exact keys:
title_promise_fulfillment (0-30 int), search_intent_alignment (0-25 int), topical_relevance (0-20 int), content_completeness (0-15 int), practical_usefulness (0-10 int), critical_failures (list of strings), warnings (list of strings), suggested_corrections (list of strings).

Check carefully:
1. Does the introduction answer the primary search query immediately?
2. Does the body deliver EVERY promise in the title (exact numerical count, target room/space size, budget/renter constraints)?
3. Are ALL H2/H3 headings directly relevant to the title and primary keyword (flag unrelated sections or generic filler)?
4. Is the advice specific and practical (why it works, how to do it, materials/dimensions, limitations/alternatives)?
5. Are there any invented stats, fake expert quotes, or unsafe recommendations?

Inputs:
- Title: {title}
- Primary Keyword: {primary_keyword}
- Search Intent: {search_intent}
- Title Promise / Brief Summary: {brief_summary}
- Headings: {headings}
- Introduction: {intro}
- Article Excerpt: {body_excerpt}
"""


def _extract_subject_tokens(text: str) -> list[str]:
    tokens = [
        w.lower()
        for w in re.findall(r"\b[a-z]{3,}\b", (text or "").lower())
        if w.lower() not in _GENERIC_STOPWORDS
    ]
    return list(dict.fromkeys(tokens))


def _token_matches_text(token: str, text_lower: str) -> bool:
    if token in text_lower:
        return True
    if len(token) > 4 and token.endswith("s") and token[:-1] in text_lower:
        return True
    if len(token) > 4 and f"{token}s" in text_lower:
        return True
    return False


def _strip_aux_sections(html: str) -> BeautifulSoup:
    soup = BeautifulSoup(html or "", "html.parser")
    for sel in (".scientific-sources", ".toc", ".editorial-bento", ".editorial-notice"):
        for node in soup.select(sel):
            node.decompose()
    for h in soup.find_all(["h2", "h3"]):
        if "recommended reading" in h.get_text(" ", strip=True).lower():
            nxt = h.find_next_sibling()
            if nxt and nxt.name in {"ul", "ol"}:
                nxt.decompose()
            h.decompose()
    return soup


def validate_factual_and_safety(
    post: dict[str, Any],
    mode: str = "info",
    verified_offer: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Valida precisão factual, segurança doméstica, integridade de fontes e regras de afiliados.
    Retorna {"passed": bool, "critical_issues": list[str], "warnings": list[str]}.
    """
    html = str(post.get("html") or "")
    soup = BeautifulSoup(html, "html.parser")
    plain_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()

    critical_issues: list[str] = []
    warnings: list[str] = []

    # 1. Segurança doméstica
    for pat, msg in _UNSAFE_HOUSEHOLD_PATTERNS:
        if pat.search(plain_text):
            critical_issues.append(msg)

    # 2. Citações/estatísticas/ratings fabricados
    for pat, msg in _FABRICATED_QUOTE_PATTERNS:
        if pat.search(plain_text):
            warnings.append(msg)

    # Verifica se <blockquote> inventa um nome de pessoa falsa ou estudo
    for bq in soup.find_all("blockquote"):
        bq_text = bq.get_text(" ", strip=True)
        if re.search(r"—\s*[A-Z][a-z]+\s+[A-Z][a-z]+", bq_text):
            warnings.append("Blockquote attributes quote to a named person; ensure it is not an invented expert quotation.")

    # 3. Links externos em Helpful Resources (proíbe homepages genéricas nuas)
    sources_sec = soup.select_one(".scientific-sources")
    if sources_sec:
        for a in sources_sec.find_all("a", href=True):
            href = str(a.get("href") or "").strip()
            if re.fullmatch(r"https?://(?:www\.)?[a-z0-9.-]+/?", href, flags=re.IGNORECASE):
                warnings.append(f"Generic homepage link detected in Helpful Resources ({href}); use specific guide or search query URL.")

    # 4. Regras estritas de afiliados
    has_disclosure = "Disclosure: This page may contain affiliate links." in html
    if mode == "info":
        if has_disclosure or re.search(r'href=["\'][^"\']*(?:amazon\.com|amzn\.to|tag=)', html, flags=re.IGNORECASE):
            critical_issues.append("Affiliate link or disclosure found in mode=info article.")
        if re.search(r"\$\d+(?:\.\d{2})?\s*(?:on amazon|price|retails for)", plain_text, flags=re.IGNORECASE):
            warnings.append("Unverified product pricing claim found in informational article.")
    elif mode == "offer":
        if not has_disclosure:
            critical_issues.append("Missing required FTC disclosure in mode=offer article.")
        if verified_offer:
            offer_link = str(verified_offer.get("link") or "").strip()
            offer_name = str(verified_offer.get("name") or "").strip()
            if offer_link and offer_link not in html:
                warnings.append(f"Verified offer link for '{offer_name}' not included in mode=offer HTML.")
            # Não inventar preços diferentes do verificado
            verified_price = verified_offer.get("verified_price")
            if verified_price is not None:
                mentioned_prices = re.findall(r"\$(\d+(?:\.\d{1,2})?)", plain_text)
                for p_str in mentioned_prices:
                    try:
                        if abs(float(p_str) - float(verified_price)) > 0.05:
                            warnings.append(f"Mentioned price (${p_str}) differs from verified catalog price (${verified_price}).")
                    except ValueError:
                        pass

    return {
        "passed": len(critical_issues) == 0,
        "critical_issues": critical_issues,
        "warnings": warnings,
    }


def validate_pinterest_consistency(
    post: dict[str, Any],
    brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verifica se os 3 ângulos do Pinterest representam fielmente o artigo e suas promessas."""
    article_title = str(post.get("title") or "").strip()
    article_html = str(post.get("html") or "")
    primary_kw = str((brief or {}).get("primary_keyword") or "")
    subject_tokens = _extract_subject_tokens(f"{article_title} {primary_kw}")

    article_promise = extract_promised_item_count(article_title)
    num_check = validate_numerical_promise(article_title, article_html)
    delivered_items = int(num_check.get("delivered_count") or 0)

    issues: list[str] = []
    warnings: list[str] = []

    pin_blocks: list[tuple[str, dict[str, Any]]] = []
    if post.get("pin_title") or post.get("pin_description"):
        pin_blocks.append((
            "main",
            {
                "pin_title": post.get("pin_title", ""),
                "pin_description": post.get("pin_description", ""),
                "pin_keywords": post.get("pin_keywords", ""),
            },
        ))
    for key in ("pin_educational", "pin_problem_solution", "pin_seo_search"):
        blk = post.get(key)
        if isinstance(blk, dict):
            pin_blocks.append((key, blk))

    for label, blk in pin_blocks:
        p_title = str(blk.get("pin_title") or "").strip()
        p_desc = str(blk.get("pin_description") or "").strip()
        combined_pin = f"{p_title} {p_desc}".lower()

        if subject_tokens and not any(_token_matches_text(tok, combined_pin) for tok in subject_tokens):
            issues.append(f"Pinterest metadata ({label}) does not reflect the article's core subject.")

        pin_num = extract_promised_item_count(p_title)
        if pin_num is not None:
            max_allowed = article_promise if article_promise is not None else delivered_items
            if max_allowed > 0 and pin_num > max_allowed:
                issues.append(
                    f"Pinterest title ({label}) promises {pin_num} items, exceeding article delivery ({max_allowed})."
                )

    # Verifica se os 3 ângulos são distintos entre si
    titles_3 = [
        str((post.get(k) or {}).get("pin_title") or "").strip().lower()
        for k in ("pin_educational", "pin_problem_solution", "pin_seo_search")
        if isinstance(post.get(k), dict)
    ]
    if len(titles_3) == 3 and len(set(titles_3)) < 2:
        warnings.append("Pinterest 3-pin titles are overly identical across educational, problem_solution, and seo_search angles.")

    return {
        "consistent": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
    }


def _evaluate_deterministic(
    post: dict[str, Any],
    brief: dict[str, Any] | None = None,
    mode: str = "info",
    verified_offer: dict[str, Any] | None = None,
) -> dict[str, Any]:
    title = str(post.get("title") or "").strip()
    html = str(post.get("html") or "")
    primary_kw = str((brief or {}).get("primary_keyword") or post.get("primary_keyword") or "").strip()
    topic_name = str((brief or {}).get("topic_name") or "").strip()
    search_intent = str((brief or {}).get("search_intent") or "informational").strip().lower()
    format_intent = str((brief or {}).get("editorial_format_intent") or "").strip().lower()

    clean_soup = _strip_aux_sections(html)
    plain_text = re.sub(r"\s+", " ", clean_soup.get_text(" ", strip=True)).strip()
    plain_lower = plain_text.lower()
    words = re.findall(r"\b[a-zA-Z]{2,}\b", plain_text)
    word_count = len(words)

    paragraphs = [
        re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        for p in clean_soup.find_all("p")
        if len(p.get_text(" ", strip=True).split()) >= 5
    ]
    intro_text = " ".join(paragraphs[:2]).lower() if paragraphs else plain_lower[:500]
    conclusion_text = paragraphs[-1].lower() if paragraphs else plain_lower[-400:]

    substantive_headings: list[str] = []
    for h in clean_soup.find_all(["h2", "h3"]):
        txt = h.get_text(" ", strip=True)
        low = txt.lower()
        if not txt or any(ex in low for ex in _EXCLUDED_HEADING_KEYWORDS):
            continue
        if h.find_parent(class_="quick-win"):
            continue
        substantive_headings.append(txt)

    h2_headings = [
        h.get_text(" ", strip=True)
        for h in clean_soup.find_all("h2")
        if h.get_text(" ", strip=True)
        and not any(ex in h.get_text(" ", strip=True).lower() for ex in _EXCLUDED_HEADING_KEYWORDS)
    ]

    critical_failures: list[str] = []
    warnings: list[str] = []
    issues: list[dict[str, str]] = []
    suggested_corrections: list[str] = []

    def _add_issue(code: str, dimension: str, severity: str, detail: str, fix: str) -> None:
        issues.append({
            "code": code,
            "dimension": dimension,
            "severity": severity,
            "detail": detail,
            "suggested_fix": fix,
        })
        if fix not in suggested_corrections:
            suggested_corrections.append(fix)
        if severity == "critical":
            critical_failures.append(detail)
        elif severity in {"medium", "low"}:
            warnings.append(detail)

    # ── 1. Title Promise Fulfillment (30 pts) ─────────────────────────────────
    dim_promise = 30
    num_check = validate_numerical_promise(title, html)
    if num_check["has_numerical_promise"] and not num_check["fulfilled"]:
        dim_promise -= 24
        _add_issue(
            "UNFULFILLED_NUMERICAL_PROMISE",
            "title_promise_fulfillment",
            "critical",
            f"Title promises {num_check['promised_count']} items, but article delivers only {num_check['delivered_count']}.",
            f"Add {num_check['shortfall']} distinct, useful items or align the title count to {num_check['delivered_count']}.",
        )

    # Small-space vs large-room constraint check
    title_has_small = bool(_SMALL_SPACE_MARKERS.search(title))
    if title_has_small:
        small_hits = len(_SMALL_SPACE_MARKERS.findall(plain_lower))
        large_hits = len(_LARGE_SPACE_MARKERS.findall(plain_lower))
        if large_hits > small_hits or small_hits == 0:
            dim_promise -= 20
            _add_issue(
                "SPACE_CONSTRAINT_MISMATCH",
                "title_promise_fulfillment",
                "critical",
                "Title targets small spaces/apartments, but the article fails to focus on small-space constraints or discusses large rooms instead.",
                "Refocus recommendations on compact dimensions, vertical storage, and small-room clearances.",
            )

    # Subject tokens match across title, intro, and headings
    subject_tokens = _extract_subject_tokens(f"{title} {primary_kw}")
    if subject_tokens:
        intro_matches = sum(1 for t in subject_tokens if _token_matches_text(t, intro_text))
        body_matches = sum(1 for t in subject_tokens if _token_matches_text(t, plain_lower))
        heading_blob = " ".join(substantive_headings).lower()
        heading_matches = sum(1 for t in subject_tokens if _token_matches_text(t, heading_blob))

        if body_matches / len(subject_tokens) < 0.4 or intro_matches == 0:
            dim_promise -= 22
            _add_issue(
                "INTRO_OR_SUBJECT_MISMATCH",
                "title_promise_fulfillment",
                "critical",
                "Main keyword/subject is missing from the introduction or article addresses a different problem than the title.",
                f"Address '{primary_kw or title}' directly in the opening paragraph and integrate core title concepts throughout.",
            )
        elif intro_matches / len(subject_tokens) < 0.4:
            dim_promise -= 6
            _add_issue(
                "WEAK_INTRO_PROMISE",
                "title_promise_fulfillment",
                "medium",
                "Introduction only loosely references the core promise in the title.",
                "Strengthen the first paragraph to establish the exact reader problem and promised outcome.",
            )

        if heading_matches == 0 and substantive_headings:
            dim_promise -= 8
            _add_issue(
                "HEADINGS_MISSING_CORE_SUBJECT",
                "title_promise_fulfillment",
                "medium",
                "H2/H3 headings do not reference the core topic promised by the title.",
                "Update H2 headings so each section clearly reflects the article's promised subject.",
            )

    # Check brief must_cover / target spaces
    if brief:
        target_spaces = (brief.get("title_promise") or {}).get("target_spaces") or []
        missing_spaces = [sp for sp in target_spaces if sp.lower() not in plain_lower]
        if missing_spaces:
            dim_promise -= 15
            _add_issue(
                "MISSING_PROMISED_ROOM_OR_SCOPE",
                "title_promise_fulfillment",
                "critical",
                f"Title promises guidance for {', '.join(missing_spaces)}, which is missing from the body.",
                f"Ensure sections explicitly address {', '.join(missing_spaces)}.",
            )

    # ── 2. Search Intent Alignment (25 pts) ───────────────────────────────────
    dim_intent = 25
    is_howto = (
        format_intent in {"how_to", "checklist", "routine"}
        or search_intent == "how_to"
        or title.lower().startswith("how to ")
        or "step-by-step" in title.lower()
    )
    if is_howto:
        howto_hits = len(_HOWTO_ACTION_MARKERS.findall(plain_lower))
        if howto_hits < 4:
            dim_intent -= 18
            _add_issue(
                "HOWTO_INTENT_MISMATCH",
                "search_intent_alignment",
                "critical",
                "Title/intent promises step-by-step instructions, but the body lacks clear actionable steps.",
                "Include clear sequential instructions, tools, and step-by-step guidance.",
            )

    if "mistake" in title.lower() or format_intent == "mistakes":
        if not re.search(r"\b(mistake|avoid|wrong|pitfall|overlook|skip|error|instead)\b", plain_lower):
            dim_intent -= 15
            _add_issue(
                "MISTAKES_INTENT_MISMATCH",
                "search_intent_alignment",
                "critical",
                "Title promises common mistakes/pitfalls, but the content does not clearly identify what to avoid.",
                "Clearly call out specific mistakes and practical fixes in dedicated sections.",
            )

    if primary_kw:
        pk_tokens = _extract_subject_tokens(primary_kw)
        if pk_tokens:
            pk_cov = sum(1 for t in pk_tokens if _token_matches_text(t, plain_lower)) / len(pk_tokens)
            if pk_cov < 0.5:
                dim_intent -= 16
                _add_issue(
                    "PRIMARY_QUERY_UNANSWERED",
                    "search_intent_alignment",
                    "critical",
                    f"Article does not adequately answer the primary search query '{primary_kw}'.",
                    f"Center the main sections and FAQ on answering '{primary_kw}'.",
                )

    # Check FAQ relevance
    faq = post.get("faq")
    if isinstance(faq, list) and faq:
        faq_blob = " ".join(f"{item.get('question', '')} {item.get('answer', '')}" for item in faq if isinstance(item, dict)).lower()
        if subject_tokens and not any(_token_matches_text(t, faq_blob) for t in subject_tokens):
            dim_intent -= 6
            _add_issue(
                "IRRELEVANT_FAQ",
                "search_intent_alignment",
                "medium",
                "FAQ questions do not align closely with the article's primary search intent.",
                "Rewrite FAQ questions to answer follow-up doubts specific to the primary keyword.",
            )
    else:
        dim_intent -= 5

    # Check conclusion alignment
    if paragraphs and subject_tokens:
        if not any(_token_matches_text(t, conclusion_text) for t in subject_tokens):
            dim_intent -= 4
            _add_issue(
                "WEAK_CONCLUSION_ALIGNMENT",
                "search_intent_alignment",
                "low",
                "Closing paragraph does not clearly reinforce the original objective from the title.",
                "End with a concise summary reinforcing the main objective and next practical steps.",
            )

    # ── 3. Topical Relevance (20 pts) ─────────────────────────────────────────
    dim_topical = 20
    core_subject_tokens = set(_extract_subject_tokens(f"{title} {primary_kw} {topic_name}"))
    context_tokens = set(core_subject_tokens)
    if brief:
        for sk in (brief.get("secondary_keywords") or []):
            context_tokens.update(_extract_subject_tokens(str(sk)))

    h2_nodes = [
        h for h in clean_soup.find_all("h2")
        if h.get_text(" ", strip=True)
        and not any(ex in h.get_text(" ", strip=True).lower() for ex in _EXCLUDED_HEADING_KEYWORDS)
    ]

    unrelated_h2_count = 0
    generic_h2_count = 0
    for h_node in h2_nodes:
        h_txt = h_node.get_text(" ", strip=True)
        h_low = h_txt.lower().strip()
        if h_low in _GENERIC_HEADINGS:
            generic_h2_count += 1
        # Coleta texto da seção associada até o próximo <h2>
        sec_chunks = [h_low]
        for sib in h_node.next_siblings:
            if getattr(sib, "name", None) == "h2":
                break
            if hasattr(sib, "get_text"):
                sec_chunks.append(sib.get_text(" ", strip=True).lower())
        sec_blob = " ".join(sec_chunks)
        h_tokens = _extract_subject_tokens(h_txt)
        if core_subject_tokens and h_tokens:
            heading_hit = any(_token_matches_text(tok, h_low) for tok in context_tokens)
            section_core_hit = any(_token_matches_text(tok, sec_blob) for tok in core_subject_tokens)
            if not heading_hit and not section_core_hit:
                unrelated_h2_count += 1

    if h2_headings and unrelated_h2_count >= 2 and (unrelated_h2_count / len(h2_headings)) >= 0.4:
        dim_topical -= 16
        _add_issue(
            "UNRELATED_MAJOR_SECTIONS",
            "topical_relevance",
            "critical",
            f"{unrelated_h2_count} of {len(h2_headings)} H2 sections appear unrelated to the title and target topic.",
            "Remove off-topic headings and ensure every H2 directly supports the primary topic.",
        )
    elif unrelated_h2_count >= 1:
        dim_topical -= min(8, unrelated_h2_count * 4)
        _add_issue(
            "LOOSELY_RELATED_HEADING",
            "topical_relevance",
            "medium",
            f"{unrelated_h2_count} heading(s) have weak topical connection to the title.",
            "Make section headings more descriptive and directly tied to the main topic.",
        )

    if generic_h2_count > 0:
        dim_topical -= min(6, generic_h2_count * 3)
        _add_issue(
            "GENERIC_HEADINGS",
            "topical_relevance",
            "medium",
            f"Detected {generic_h2_count} generic heading(s) that could belong to any unrelated article.",
            "Replace generic headings with specific, topic-anchored H2/H3 titles.",
        )

    # Keyword stuffing check (natural density check)
    if primary_kw and word_count > 100:
        pk_occurrences = len(re.findall(re.escape(primary_kw.lower()), plain_lower))
        if pk_occurrences > max(12, word_count // 45):
            dim_topical -= 5
            _add_issue(
                "KEYWORD_STUFFING",
                "topical_relevance",
                "medium",
                f"Primary keyword '{primary_kw}' appears {pk_occurrences} times, indicating unnatural repetition.",
                "Use natural variations and pronouns instead of repeating the exact keyword.",
            )

    # ── 4. Content Completeness (15 pts) ──────────────────────────────────────
    dim_completeness = 15
    suggested_range = (brief or {}).get("suggested_word_range") or {"min": 700, "technical_fallback_min": 600}
    min_guideline = int(suggested_range.get("min", 700))
    if word_count < 380:
        dim_completeness -= 12
        _add_issue(
            "THIN_CONTENT_CRITICAL",
            "content_completeness",
            "critical",
            f"Article is severely under-developed ({word_count} words < 380).",
            "Expand sections with practical steps, measurements, materials, and alternatives.",
        )
    elif word_count < 600:
        dim_completeness -= 6
        _add_issue(
            "BELOW_TECHNICAL_MIN_WORDS",
            "content_completeness",
            "medium",
            f"Article length ({word_count} words) is below the 600-word technical fallback.",
            "Add concrete implementation details and limitations/alternatives to reach >= 600 words.",
        )
    elif word_count < min_guideline:
        dim_completeness -= 2
        _add_issue(
            "BELOW_ARTICLE_TYPE_GUIDELINE",
            "content_completeness",
            "low",
            f"Article length ({word_count} words) is slightly below the editorial guideline ({min_guideline} words).",
            "Consider enriching practical examples if any subtopic feels brief.",
        )

    missing_blocks: list[str] = []
    raw_soup = BeautifulSoup(html, "html.parser")
    if not raw_soup.select_one(".myth-fact"):
        missing_blocks.append("myth-fact")
    if not raw_soup.select_one(".quick-win"):
        missing_blocks.append("quick-win")
    if not raw_soup.find("blockquote"):
        missing_blocks.append("blockquote")
    if not raw_soup.select_one(".scientific-sources"):
        missing_blocks.append("scientific-sources")
    if missing_blocks:
        dim_completeness -= min(6, len(missing_blocks) * 2)
        _add_issue(
            "MISSING_HTML_BLOCKS",
            "content_completeness",
            "medium",
            f"Missing required editorial HTML element(s): {', '.join(missing_blocks)}.",
            f"Include the required HTML element(s): {', '.join(missing_blocks)}.",
        )

    faq_len = len(faq) if isinstance(faq, list) else 0
    if faq_len < 3:
        dim_completeness -= 2
        _add_issue(
            "FEW_FAQ_ITEMS",
            "content_completeness",
            "low" if faq_len == 2 else "medium",
            f"FAQ has {faq_len} item(s); 3-5 useful questions recommended.",
            "Include 3-5 complementary FAQ questions.",
        )

    # Check must_cover from brief
    if brief and isinstance(brief.get("must_cover"), list):
        must_items = [str(m) for m in brief["must_cover"] if "deliver all" not in str(m).lower()]
        uncovered = 0
        for item in must_items:
            m_tokens = _extract_subject_tokens(item)
            if m_tokens and not any(_token_matches_text(t, plain_lower) for t in m_tokens[:4]):
                uncovered += 1
        if must_items and uncovered >= max(2, len(must_items) - 1):
            dim_completeness -= 8
            _add_issue(
                "MISSING_PROMISED_BRIEF_TOPICS",
                "content_completeness",
                "critical",
                "Multiple must-cover topics from the Editorial Brief are missing from the article.",
                "Ensure every must-cover deliverable in the Editorial Brief is clearly covered.",
            )

    # ── 5. Practical Usefulness (10 pts) ──────────────────────────────────────
    dim_practical = 10
    detail_hits = len(_PRACTICAL_DETAIL_MARKERS.findall(plain_lower))
    why_how_hits = len(_WHY_HOW_MARKERS.findall(plain_lower))
    if detail_hits < 3:
        dim_practical -= 4
        _add_issue(
            "LOW_SPECIFICITY",
            "practical_usefulness",
            "medium",
            "Article lacks concrete dimensions, materials, or tool specifications.",
            "Add specific materials, dimensions, clearances, and tool details.",
        )
    if why_how_hits < 3:
        dim_practical -= 3
        _add_issue(
            "MISSING_WHY_OR_ALTERNATIVES",
            "practical_usefulness",
            "medium",
            "Article needs clearer explanations of why recommendations work, limitations, or practical alternatives.",
            "Explain why each approach works plus limitations and budget/space alternatives.",
        )

    # Clichês e repetição
    ai_hits = sum(1 for pat in _AI_CLICHE_PATTERNS if re.search(pat, plain_text, flags=re.IGNORECASE))
    if ai_hits >= 2:
        dim_practical -= 3
        _add_issue(
            "GENERIC_AI_FILLER",
            "practical_usefulness",
            "medium",
            f"Detected {ai_hits} generic AI filler phrases.",
            "Replace generic phrasing with direct, natural US editorial instructions.",
        )

    repeated_phrases = _detect_repetitive_phrases(plain_text)
    if len(repeated_phrases) >= 3:
        dim_practical -= 2
        _add_issue(
            "REPETITIVE_CONTENT",
            "practical_usefulness",
            "low",
            f"Repeated 4-word phrases detected: {', '.join(repeated_phrases[:3])}.",
            "Eliminate repetitive advice across sections.",
        )

    # Factual, safety, affiliate, and Pinterest consistency checks
    factual_safety = validate_factual_and_safety(post, mode=mode, verified_offer=verified_offer)
    for crit in factual_safety["critical_issues"]:
        dim_practical = max(0, dim_practical - 5)
        _add_issue(
            "FACTUAL_OR_SAFETY_FAILURE",
            "practical_usefulness",
            "critical",
            crit,
            "Remove unsafe or policy-violating claim immediately.",
        )
    for warn in factual_safety["warnings"]:
        _add_issue(
            "FACTUAL_OR_SAFETY_WARNING",
            "practical_usefulness",
            "low",
            warn,
            "Verify or generalize claim into an editorial insight without invented credentials/stats.",
        )

    pin_check = validate_pinterest_consistency(post, brief=brief)
    for p_issue in pin_check["issues"]:
        _add_issue(
            "PINTEREST_PROMISE_MISMATCH",
            "title_promise_fulfillment",
            "medium",
            p_issue,
            "Align Pinterest titles and descriptions with the actual article title and delivered items.",
        )

    scores = {
        "title_promise_fulfillment": max(0, min(30, dim_promise)),
        "search_intent_alignment": max(0, min(25, dim_intent)),
        "topical_relevance": max(0, min(20, dim_topical)),
        "content_completeness": max(0, min(15, dim_completeness)),
        "practical_usefulness": max(0, min(10, dim_practical)),
    }
    total_score = sum(scores.values())

    return {
        **scores,
        "consistency_score": total_score,
        "critical_failures": list(dict.fromkeys(critical_failures)),
        "warnings": list(dict.fromkeys(warnings)),
        "issues": issues,
        "suggested_corrections": list(dict.fromkeys(suggested_corrections)),
        "factual_safety": factual_safety,
        "pinterest_consistency": pin_check,
        "word_count": word_count,
        "headings": substantive_headings,
        "intro_excerpt": intro_text[:450],
        "body_excerpt": plain_text[:2200],
    }


def _resolve_decision(consistency_score: int, critical_failures: list[str]) -> str:
    if critical_failures:
        return "REJECTED"
    if consistency_score >= 90:
        return "APPROVED"
    if consistency_score >= 80:
        return "APPROVED_WITH_WARNINGS"
    if consistency_score >= 70:
        return "TARGETED_REWRITE"
    return "REJECTED"


def audit_title_content_consistency(
    post: dict[str, Any],
    brief: dict[str, Any] | None = None,
    client: GeminiClient | None = None,
    mode: str = "info",
    verified_offer: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Auditoria híbrida (determinística + semântica opcional via Gemini) que avalia
    se o artigo cumpre a promessa do título, intenção de busca, relevância, completude e utilidade.
    """
    det = _evaluate_deterministic(post, brief=brief, mode=mode, verified_offer=verified_offer)
    semantic_used = False

    if client is not None:
        try:
            title = str(post.get("title") or "").strip()
            primary_kw = str((brief or {}).get("primary_keyword") or title).strip()
            search_intent = str((brief or {}).get("search_intent") or "informational").strip()
            brief_summary = str((brief or {}).get("promised_outcome") or "").strip()
            llm_res = client.generate_json(
                _SEMANTIC_AUDIT_PROMPT.format(
                    title=title,
                    primary_keyword=primary_kw,
                    search_intent=search_intent,
                    brief_summary=brief_summary,
                    headings=", ".join(det["headings"][:15]),
                    intro=det["intro_excerpt"],
                    body_excerpt=det["body_excerpt"],
                ),
                max_output_tokens=900,
            )
            if isinstance(llm_res, dict):
                semantic_used = True
                # Combina pontuações de forma conservadora (60% determinístico / 40% semântico)
                # e preserva todas as falhas críticas determinísticas.
                bounds = (
                    ("title_promise_fulfillment", 30),
                    ("search_intent_alignment", 25),
                    ("topical_relevance", 20),
                    ("content_completeness", 15),
                    ("practical_usefulness", 10),
                )
                for dim, cap in bounds:
                    raw_llm = llm_res.get(dim)
                    if isinstance(raw_llm, (int, float)):
                        clamped_llm = max(0, min(cap, int(round(raw_llm))))
                        blended = int(round(det[dim] * 0.6 + clamped_llm * 0.4))
                        det[dim] = min(det[dim], blended) if det["critical_failures"] else blended

                for crit in (llm_res.get("critical_failures") or []):
                    c_str = str(crit).strip()
                    if c_str and c_str not in det["critical_failures"]:
                        det["critical_failures"].append(c_str)
                for warn in (llm_res.get("warnings") or []):
                    w_str = str(warn).strip()
                    if w_str and w_str not in det["warnings"]:
                        det["warnings"].append(w_str)
                for fix in (llm_res.get("suggested_corrections") or []):
                    f_str = str(fix).strip()
                    if f_str and f_str not in det["suggested_corrections"]:
                        det["suggested_corrections"].append(f_str)
        except Exception as exc:
            LOG.warning("[TitleContentAudit] Avaliação semântica Gemini ignorada (usando determinística): %s", exc)

    final_score = (
        det["title_promise_fulfillment"]
        + det["search_intent_alignment"]
        + det["topical_relevance"]
        + det["content_completeness"]
        + det["practical_usefulness"]
    )
    decision = _resolve_decision(final_score, det["critical_failures"])

    return {
        "consistency_score": final_score,
        "title_promise_fulfillment": det["title_promise_fulfillment"],
        "search_intent_alignment": det["search_intent_alignment"],
        "topical_relevance": det["topical_relevance"],
        "content_completeness": det["content_completeness"],
        "practical_usefulness": det["practical_usefulness"],
        "critical_failures": det["critical_failures"],
        "warnings": det["warnings"],
        "issues": det["issues"],
        "suggested_corrections": det["suggested_corrections"],
        "factual_safety": det["factual_safety"],
        "pinterest_consistency": det["pinterest_consistency"],
        "semantic_evaluation_used": semantic_used,
        "decision": decision,
    }
