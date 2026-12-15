from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
from typing import Any

from .editorial_brief import build_editorial_brief
from .gemini_client import GeminiClient
from .topics import Topic

ALLOWED_TAGS = {
    "home-organization",
    "kitchen",
    "decor",
    "garden",
    "home-office",
    "pets",
}

# ──────────────────────────────────────────────────────────────────────────────
# Prompt único: gera título + artigo completo em 1 chamada Gemini
# ──────────────────────────────────────────────────────────────────────────────
CONTENT_PROMPT = """\
Write a high-quality, inspiring, and deeply practical home and lifestyle article for a discerning US audience that strictly follows the Editorial Brief below.
Return a strict JSON object only (no markdown, no code fences) with EXACTLY these keys:
title, slug, meta_description, html, image_query, gallery_queries, pin_title, pin_description, pin_keywords, alt_text, tag, faq, pin_educational, pin_problem_solution, pin_seo_search

CRITICAL JSON RULES (read carefully before generating):
- NO literal newlines inside any JSON string value — use \\n instead.
- Escape all double-quote characters inside strings with \\".
- The entire response must be a single valid JSON object.
- Do NOT wrap in ```json or any markdown.

EDITORIAL BRIEF (MUST GUIDE THE ENTIRE ARTICLE):
- topic_name: {topic_name}
- primary_keyword: {primary_keyword}
- secondary_keywords: {secondary_keywords}
- search_intent: {search_intent}
- article_type: {article_type}
- target_audience: {target_audience}
- reader_problem: {reader_problem}
- promised_outcome: {promised_outcome}
- planned_title: {planned_title}
- title_promise: {title_promise}
- must_cover: {must_cover}
- must_avoid: {must_avoid}
- related_questions: {related_questions}
- article_outline: {article_outline}
- suggested_word_range: {suggested_word_range}
- angle: {angle}
- mode: {mode}
- offer_name: {offer_name}
- offer_link: {offer_link}

MANDATORY EDITORIAL RULES:
1. PRIMARY OBJECTIVE:
   - The article MUST deliver 100% of what its title promises.
   - Maintain strict alignment between primary_keyword, search_intent, title, introduction, H2/H3 headings, body, practical recommendations, FAQ, conclusion, meta_description, and Pinterest metadata.
   - Never write generic lifestyle filler that could belong to an unrelated topic.
   - Write in warm, authoritative, practical US English ("Modern Organic Living" philosophy: clean aesthetics, functional storage, cozy textures, natural materials, and smart everyday habits).
   - Focus on the reader ("you"). Do NOT invent fictitious personal anecdotes or fake first-person stories ("I", "my personal struggle").

2. INTRODUCTION:
   - Address the main search intent immediately in the opening paragraph.
   - Mention the primary topic and primary_keyword naturally.
   - Establish the reader's problem and state clearly what the article helps the reader accomplish.
   - Avoid generic fluff openings.

3. HEADINGS:
   - Every H2 and H3 must directly support the main topic and accurately describe its section.
   - Avoid generic headings like "Introduction", "Tips", "Overview", or "Conclusion".
   - Avoid unnecessary or off-topic sections.

4. CONTENT DEPTH, SPECIFICITY & LENGTH:
   - Follow the suggested_word_range guideline ({suggested_word_range}), prioritizing completeness and practical usefulness over padding (minimum technical floor: 600 words).
   - For every recommendation, explain WHY it works AND HOW to implement it.
   - Include realistic materials, dimensions/clearances, and tools when appropriate.
   - Explain practical limitations, trade-offs, and alternatives for different budgets and space constraints (e.g., small spaces, renters vs homeowners).
   - Use short paragraphs, clear H2/H3 hierarchy, and lists when they improve readability.
   - Avoid keyword stuffing, repetitive paragraphs, and repeating the same advice in multiple sections.

5. NUMERICAL PROMISES:
   - If the title includes a specific count (e.g., "7 Ideas", "5 Steps", "10 Ways"), you MUST deliver ALL of those distinct, genuinely useful items as clearly numbered H2/H3 sections or list items.

6. CONCLUSION:
   - Reinforce the original objective from the title and summarize practical next steps without introducing unrelated subjects.

7. FAQ:
   - For "faq": array of 3-5 objects [{{"question":"...","answer":"..."}}].
   - Questions must complement the primary search intent (informed by related_questions) without repeating entire body sections verbatim.

8. FACTUAL ACCURACY & HOUSEHOLD SAFETY:
   - NEVER invent expert quotations, named professionals, research studies, statistics, percentages, product specs, prices, review counts, ratings, or fake external article URLs.
   - NEVER present an invented quote as an expert statement; use an original editorial insight inside <blockquote>...</blockquote>.
   - NEVER recommend unsafe household practices (such as storing cleaning chemicals in food/beverage containers, mixing bleach with ammonia/vinegar, or claiming toxic plants are pet-safe).
   - Consider children, pets, ventilation, manufacturer instructions, electrical safety, and material compatibility where relevant, and qualify uncertain claims.

9. AFFILIATE CONTENT INTEGRITY:
   - If mode=offer: recommend ONLY the verified product '{offer_name}' ({offer_link}), explain the reader benefit BEFORE introducing the product, keep editorial value primary, never invent specs or prices, and include the exact sentence "Disclosure: This page may contain affiliate links."
   - If mode=info: do NOT include any affiliate links, product sales pitches, or disclosure sentences.

Allowed tag values (pick one, lowercase-hyphenated):
{allowed_tags}

Required HTML elements inside "html" field:
1. Dilemma & Solution Box: <div class='myth-fact'><div class='myth-header'>Common Dilemma</div><div class='myth-body'>...</div><div class='fact-header'>Practical Solution</div><div class='fact-body'>...</div></div>
2. Actionable Step / Quick Win: <div class='quick-win'><h3>Practical Daily Action</h3><p>...</p></div>
3. Original Editorial Insight Quote (NO invented person/study): <blockquote>...</blockquote>
4. Exactly 5 internal link placeholders:
   href="#recent-1" (anchor: related home guide)
   href="#recent-2" (anchor: practical organizing strategy)
   href="#recent-3" (anchor: everyday design tip)
   href="#recent-4" (anchor: room styling breakdown)
   href="#recent-5" (anchor: explore more [tag] articles)
5. Mandatory Resources Section at the end of the body:
   <section class='scientific-sources'><h2>Helpful Resources & Guides</h2><ul><li><a href='https://www.thespruce.com/search?q=...' target='_blank' rel='noopener noreferrer'>The Spruce — Practical Home Guide</a></li><li><a href='https://www.architecturaldigest.com/search?q=...' target='_blank' rel='noopener noreferrer'>Architectural Digest — Interior Design Inspiration</a></li><li><a href='https://www.bhg.com/search?q=...' target='_blank' rel='noopener noreferrer'>Better Homes & Gardens — Living & Organization</a></li></ul></section>
   (Include 2-4 references to reputable authorities such as The Spruce, Architectural Digest, Better Homes & Gardens, Bob Vila, HGTV, or Good Housekeeping using specific topic/search URLs — NEVER generic bare homepage URLs).

Metadata & Pinterest SEO rules (all Pinterest titles/descriptions must strictly match the article's real topic and delivered items — NEVER promise items absent from the article):
- "title": clear, high-CTR, accurate SEO title (40–70 chars) aligned with planned_title. Avoid first-person ("I", "my"), celebrity gossip, and prefixes like "Stop Overcomplicating".
- "slug": URL-friendly version of the title (lowercase, hyphens, max 80 chars, no extension).
- "meta_description": 140–160 chars, compelling, aligned with primary_keyword and search_intent.
- "image_query": 3–5 word natural Pexels search query for the main hero photo.
- "gallery_queries": array of 3 distinct 3–5 word Pexels search queries showing complementary room angles, styling details, or materials related to the article.
- "pin_title": 40–70 chars, benefit-driven for US Pinterest searchers.
- "pin_description": 150–250 chars, natural US English. First 90 chars must hook with the primary keyword + concrete benefit, and MUST end with a click + save CTA (e.g., "Tap to read the full guide and save this pin!").
- "pin_keywords": 4–6 clean US Pinterest search phrases (2–4 words each, comma-separated).
- "alt_text": accurate, descriptive image alt text (10–20 words).
- "pin_educational": {{"pin_title": "40-70 chars step-by-step/how-to learning angle", "pin_description": "140-260 chars practical learning preview + tap/read & save CTA", "pin_keywords": "4-6 search phrases", "overlay_headline": "22-42 chars punchy graphic headline", "overlay_subtitle": "32-64 chars curiosity preview of steps inside", "cta_text": "READ FULL GUIDE ->"}}
- "pin_problem_solution": {{"pin_title": "40-70 chars specific reader problem & realistic fix", "pin_description": "140-260 chars pain point, curiosity hook + click & save CTA", "pin_keywords": "4-6 search phrases", "overlay_headline": "22-42 chars punchy fix headline", "overlay_subtitle": "32-64 chars specific mistake/fix teaser", "cta_text": "SEE THE FIXES ->"}}
- "pin_seo_search": {{"pin_title": "40-70 chars natural Pinterest search phrases & topic relevance", "pin_description": "140-260 chars search-rich preview + tap to view all ideas & save CTA", "pin_keywords": "4-6 search phrases", "overlay_headline": "22-42 chars punchy ideas headline", "overlay_subtitle": "32-64 chars value teaser inviting clicks", "cta_text": "VIEW ALL IDEAS ->"}}
"""

TARGETED_REWRITE_PROMPT = """\
You are revising an existing Homewise Living article draft to fix specific editorial and title-to-content consistency audit issues.
Return a strict JSON object only (no markdown, no code fences) with EXACTLY these 15 keys:
title, slug, meta_description, html, image_query, gallery_queries, pin_title, pin_description, pin_keywords, alt_text, tag, faq, pin_educational, pin_problem_solution, pin_seo_search

CRITICAL ISSUES TO FIX (do not ignore any of these):
{issues_list}

SUGGESTED CORRECTIONS:
{corrections_list}

EDITORIAL BRIEF TO RESPECT:
- topic_name: {topic_name}
- primary_keyword: {primary_keyword}
- search_intent: {search_intent}
- title: {title}
- must_cover: {must_cover}
- mode: {mode}
- offer_name: {offer_name}
- offer_link: {offer_link}

RULES:
- Preserve all required HTML blocks (.myth-fact, .quick-win, original insight <blockquote>, exactly 5 placeholders #recent-1..#recent-5, <section class='scientific-sources'>).
- Keep the exact count of numbered items promised in the title.
- Keep mode={mode} affiliate rules strictly enforced.
- Ensure pin_educational, pin_problem_solution, and pin_seo_search accurately match the revised article.
- NO literal newlines inside JSON string values (use \\n); escape double quotes with \\".

DRAFT JSON TO REVISE:
{draft_json}
"""


def normalize_tag(raw: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in (raw or ""))
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    cleaned = cleaned.strip("-")
    return cleaned if cleaned in ALLOWED_TAGS else ""


def _postprocess_article_payload(
    payload: dict[str, Any],
    topic: Topic,
    mode: str,
    editorial_brief: dict[str, Any] | None = None,
    validate_strict: bool = True,
) -> dict[str, Any]:
    required = [
        "title",
        "slug",
        "meta_description",
        "html",
        "image_query",
        "pin_title",
        "pin_description",
        "alt_text",
    ]
    for key in required:
        if key not in payload or not isinstance(payload[key], str) or not payload[key].strip():
            raise ValueError(f"Campo obrigatório ausente ou inválido: {key}")

    cleaned_slug = _clean_slug(payload["slug"])
    final_tag = normalize_tag(str(payload.get("tag", ""))) or normalize_tag(topic.tag) or "home-organization"
    payload["slug"] = cleaned_slug
    payload["tag"] = final_tag

    raw_gallery_queries = payload.get("gallery_queries")
    gallery_queries: list[str] = []
    if isinstance(raw_gallery_queries, list):
        for q in raw_gallery_queries:
            q_str = str(q or "").strip()
            if q_str and q_str not in gallery_queries:
                gallery_queries.append(q_str)
    if not gallery_queries:
        gallery_queries = [
            payload["image_query"].strip(),
            f"{topic.name} interior detail",
            f"modern {final_tag.replace('-', ' ')} aesthetic",
        ]
    payload["gallery_queries"] = gallery_queries[:4]

    pin_title = str(payload.get("pin_title", "")).strip()
    if not (40 <= len(pin_title) <= 70):
        pin_title = _build_pin_title(payload["title"], cleaned_slug, payload.get("meta_description", ""), final_tag)
    payload["pin_title"] = pin_title

    pin_desc = str(payload.get("pin_description", "")).strip()
    if not (140 <= len(pin_desc) <= 260):
        pin_desc = _build_pin_description(
            payload["title"],
            cleaned_slug,
            final_tag,
            payload.get("meta_description", ""),
            payload.get("html", ""),
        )
    payload["pin_description"] = pin_desc

    pin_kws = str(payload.get("pin_keywords", "")).strip()
    payload["pin_keywords"] = pin_kws

    def _normalize_sub_pin(raw: Any, default_title: str, default_desc: str, default_kws: str) -> dict[str, str]:
        if not isinstance(raw, dict):
            return {"pin_title": default_title, "pin_description": default_desc, "pin_keywords": default_kws}
        t = str(raw.get("pin_title", "")).strip() or default_title
        d = str(raw.get("pin_description", "")).strip() or default_desc
        k = str(raw.get("pin_keywords", "")).strip() or default_kws
        sub = {"pin_title": t, "pin_description": d, "pin_keywords": k}
        for opt_key in ("overlay_headline", "overlay_subtitle", "cta_text"):
            val = str(raw.get(opt_key, "")).strip()
            if val:
                sub[opt_key] = val
        return sub

    payload["pin_educational"] = _normalize_sub_pin(
        payload.get("pin_educational"), payload["pin_title"], payload["pin_description"], payload["pin_keywords"]
    )
    payload["pin_problem_solution"] = _normalize_sub_pin(
        payload.get("pin_problem_solution"), payload["pin_title"], payload["pin_description"], payload["pin_keywords"]
    )
    payload["pin_seo_search"] = _normalize_sub_pin(
        payload.get("pin_seo_search"), payload["pin_title"], payload["pin_description"], payload["pin_keywords"]
    )

    if mode == "info":
        payload["html"] = payload["html"].replace("Disclosure: This page may contain affiliate links.", "")

    payload["faq"] = _normalize_faq(payload.get("faq"))
    payload["recipe"] = None

    payload["html"] = ensure_scientific_links(payload["html"], topic.name, final_tag)

    if editorial_brief and editorial_brief.get("primary_keyword"):
        payload["primary_keyword"] = editorial_brief["primary_keyword"]
        payload["search_intent"] = editorial_brief.get("search_intent", "informational")

    if validate_strict:
        is_valid, reason = validate_article_quality(payload, topic.name)
        if not is_valid:
            raise ValueError(f"Artigo gerado rejeitado no controle editorial: {reason}")

    return payload


def generate_article(
    client: GeminiClient,
    topic: Topic,
    title_hint: str,
    mode: str,
    offer: dict[str, Any] | None,
    editorial_brief: dict[str, Any] | None = None,
    validate_strict: bool = True,
) -> dict[str, Any]:
    """
    Gera artigo completo (incluindo título final) guiado pelo Editorial Brief.
    Preserva assinatura retrocompatível quando editorial_brief não é passado.
    """
    brief = editorial_brief or build_editorial_brief(
        topic=topic,
        title_hint=title_hint,
        mode=mode,
        offer=offer,
        client=None,
    )
    word_range = brief.get("suggested_word_range") or {}
    word_range_str = f"{word_range.get('min', 700)}-{word_range.get('max', 1400)} words (target ~{word_range.get('target', 1000)})"
    target_tokens = 6144 if int(word_range.get("max", 1400)) >= 1500 else 4800

    payload = client.generate_json(
        CONTENT_PROMPT.format(
            topic_name=brief.get("topic_name", topic.name),
            primary_keyword=brief.get("primary_keyword", topic.name.lower()),
            secondary_keywords=", ".join(brief.get("secondary_keywords") or []),
            search_intent=brief.get("search_intent", "informational"),
            article_type=brief.get("article_type", "ideas_and_inspiration"),
            target_audience=brief.get("target_audience", "US homeowners and renters"),
            reader_problem=brief.get("reader_problem", ""),
            promised_outcome=brief.get("promised_outcome", ""),
            planned_title=brief.get("title", title_hint),
            title_promise=json.dumps(brief.get("title_promise") or {}, ensure_ascii=False),
            must_cover="; ".join(brief.get("must_cover") or []),
            must_avoid="; ".join(brief.get("must_avoid") or []),
            related_questions="; ".join(brief.get("related_questions") or []),
            article_outline=json.dumps(brief.get("article_outline") or [], ensure_ascii=False),
            suggested_word_range=word_range_str,
            angle=topic.angle,
            mode=mode,
            offer_name=(offer or {}).get("name", ""),
            offer_link=(offer or {}).get("link", ""),
            allowed_tags=", ".join(sorted(ALLOWED_TAGS)),
        ),
        max_output_tokens=target_tokens,
    )

    return _postprocess_article_payload(
        payload,
        topic=topic,
        mode=mode,
        editorial_brief=brief,
        validate_strict=validate_strict,
    )


def rewrite_article_targeted(
    client: GeminiClient,
    draft_post: dict[str, Any],
    topic: Topic,
    mode: str,
    offer: dict[str, Any] | None,
    editorial_brief: dict[str, Any],
    audit_result: dict[str, Any],
    validate_strict: bool = True,
) -> dict[str, Any]:
    """
    Executa reescrita direcionada para corrigir falhas detectadas pela auditoria de consistência
    título-conteúdo, segurança factual ou duplicidade.
    """
    issues_lines = list(audit_result.get("critical_failures") or []) + [
        f"[{i.get('severity', 'medium')}] {i.get('detail', '')}"
        for i in (audit_result.get("issues") or [])
        if i.get("detail")
    ]
    corrections_lines = list(audit_result.get("suggested_corrections") or [])
    compact_draft = {
        k: draft_post.get(k)
        for k in (
            "title", "slug", "meta_description", "html", "image_query",
            "gallery_queries", "pin_title", "pin_description", "pin_keywords",
            "alt_text", "tag", "faq", "pin_educational", "pin_problem_solution", "pin_seo_search",
        )
    }

    payload = client.generate_json(
        TARGETED_REWRITE_PROMPT.format(
            issues_list="\n".join(f"- {x}" for x in issues_lines[:12]) or "- Improve title-to-content alignment",
            corrections_list="\n".join(f"- {x}" for x in corrections_lines[:12]) or "- Align headings, intro, and items with title promise",
            topic_name=editorial_brief.get("topic_name", topic.name),
            primary_keyword=editorial_brief.get("primary_keyword", topic.name.lower()),
            search_intent=editorial_brief.get("search_intent", "informational"),
            title=editorial_brief.get("title", draft_post.get("title", "")),
            must_cover="; ".join(editorial_brief.get("must_cover") or []),
            mode=mode,
            offer_name=(offer or {}).get("name", ""),
            offer_link=(offer or {}).get("link", ""),
            draft_json=json.dumps(compact_draft, ensure_ascii=False)[:14000],
        ),
        max_output_tokens=6144,
    )
    return _postprocess_article_payload(
        payload,
        topic=topic,
        mode=mode,
        editorial_brief=editorial_brief,
        validate_strict=validate_strict,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Validação Editorial de Qualidade
# ──────────────────────────────────────────────────────────────────────────────

FICTITIOUS_FIRST_PERSON_PATTERNS = [
    r"\bwhen I was diagnosed\b",
    r"\bin my personal experience\b",
    r"\bmy personal struggle\b",
    r"\bI personally struggled\b",
    r"\bI personally tried\b",
    r"\bas a former patient\b",
    r"\bmy personal journey with\b",
    r"\bI used to suffer from\b",
    r"\bmy doctor warned me personally\b",
]

FORBIDDEN_CURE_PATTERNS = [
    r"\bmiracle cure\b",
    r"\bguaranteed cure\b",
    r"\bcures (cancer|diabetes|alzheimer|dementia|hypertension|arthritis)\b",
    r"\bsecret cure\b",
    r"\binstant cure\b",
    r"\b100% cure\b",
    r"\bcure all diseases\b",
]

HOME_INDICATOR_KEYWORDS = [
    "home", "room", "space", "design", "decor", "organize", "storage",
    "tips", "practical", "kitchen", "living", "setup", "ideas", "guide",
    "simple", "clean", "furniture", "comfort", "daily", "style", "plants",
    "garden", "office", "bedroom", "closet", "pantry", "routine", "solutions",
]

ACTIONABLE_INDICATOR_KEYWORDS = [
    "practical", "daily", "routine", "step", "setup", "action",
    "habit", "habits", "guide", "how to", "timing", "schedule",
    "tips", "actionable", "strategy", "strategies", "organize", "ideas",
]

AUTHORITY_RESOURCE_PATTERN = re.compile(
    r'href=[\'"]https?://(?:www\.)?(?:thespruce\.com|architecturaldigest\.com|bhg\.com|bobvila\.com|hgtv\.com|goodhousekeeping\.com|apartmenttherapy\.com|realsimple\.com|dwell\.com|elledecor\.com|housebeautiful\.com)[^\'"]*[\'"]',
    re.IGNORECASE,
)
SCIENTIFIC_URL_PATTERN = AUTHORITY_RESOURCE_PATTERN  # Alias para compatibilidade


def _upgrade_bare_homepage_links(html: str, encoded_topic: str) -> str:
    """Substitui links genéricos de homepage (sem caminho/query) por URLs específicas de pesquisa no portal."""
    def _replace_href(match: re.Match[str]) -> str:
        quote = match.group(1)
        url = match.group(2).rstrip("/")
        return f"href={quote}{url}/search?q={encoded_topic}{quote}"

    return re.sub(
        r'href=([\'"])(https?://(?:www\.)?(?:thespruce\.com|architecturaldigest\.com|bhg\.com|bobvila\.com|hgtv\.com|goodhousekeeping\.com|apartmenttherapy\.com|realsimple\.com|dwell\.com|elledecor\.com|housebeautiful\.com)/?)\1',
        _replace_href,
        html,
        flags=re.IGNORECASE,
    )


def ensure_scientific_links(html: str, topic_name: str, tag: str) -> str:
    """
    Garante que o artigo contenha links clicáveis diretos (<a href="...">)
    para fontes de autoridade em Home, Design e Lifestyle:
    - The Spruce
    - Architectural Digest
    - Better Homes & Gardens
    - Bob Vila
    """
    if not html:
        return html

    clean_tag = (tag or "home-organization").replace("-", " ")
    topic_clean = re.sub(r"[^\w\s]", "", topic_name).strip()
    encoded_topic = urllib.parse.quote_plus(topic_clean or clean_tag)
    html = _upgrade_bare_homepage_links(html, encoded_topic)

    existing_links = AUTHORITY_RESOURCE_PATTERN.findall(html)
    if len(existing_links) >= 2:
        return html

    default_links = [
        f'<a href="https://www.thespruce.com/search?q={encoded_topic}" target="_blank" rel="noopener noreferrer">The Spruce — Practical Living & Home Guide for {topic_name}</a>',
        f'<a href="https://www.architecturaldigest.com/search?q={encoded_topic}" target="_blank" rel="noopener noreferrer">Architectural Digest — Design & Spatial Inspiration</a>',
        f'<a href="https://www.bhg.com/search?q={encoded_topic}" target="_blank" rel="noopener noreferrer">Better Homes & Gardens — Everyday Living & Organization</a>',
    ]

    sources_match = re.search(r"<section class=['\"]scientific-sources['\"]>(.*?)</section>", html, flags=re.DOTALL | re.IGNORECASE)
    if sources_match:
        section_content = sources_match.group(1)
        li_matches = list(re.finditer(r"<li>(.*?)</li>", section_content, flags=re.DOTALL | re.IGNORECASE))
        if li_matches:
            new_lis = []
            trusted_providers = [
                ("The Spruce", "https://www.thespruce.com/search?q="),
                ("Architectural Digest", "https://www.architecturaldigest.com/search?q="),
                ("Better Homes & Gardens", "https://www.bhg.com/search?q="),
            ]
            for idx, m in enumerate(li_matches):
                inner = m.group(1).strip()
                if AUTHORITY_RESOURCE_PATTERN.search(inner) or "<a " in inner:
                    new_lis.append(f"<li>{inner}</li>")
                else:
                    provider_name, provider_url = trusted_providers[idx % len(trusted_providers)]
                    li_plain = re.sub(r"<[^>]+>", "", inner).strip()
                    query = urllib.parse.quote_plus(re.sub(r"[^\w\s]", " ", li_plain)[:60].strip())
                    new_lis.append(
                        f'<li><a href="{provider_url}{query}" target="_blank" rel="noopener noreferrer">{li_plain} — {provider_name}</a></li>'
                    )
            if len(new_lis) < 2:
                for link in default_links[:2]:
                    new_lis.append(f"<li>{link}</li>")
            new_section = f"<section class='scientific-sources'><h2>Helpful Resources & Guides</h2><ul>{''.join(new_lis)}</ul></section>"
            return html[:sources_match.start()] + new_section + html[sources_match.end():]

    new_section = (
        f"<section class='scientific-sources'><h2>Helpful Resources & Guides</h2>"
        f"<ul>{''.join(f'<li>{link}</li>' for link in default_links)}</ul></section>"
    )
    return f"{html}\n{new_section}"


def validate_article_quality(post: dict[str, Any], topic_name: str) -> tuple[bool, str]:
    """
    Validação editorial sênior para Homewise Living:
    - Mínimo de 450 palavras de texto limpo
    - Presença do tópico no título ou corpo
    - Ausência de anedotas pessoais autobiográficas fictícias em 1ª pessoa
    - Ausência de promessas de cura perigosas
    - Variedade lexical (TTR >= 0.35)
    - Pelo menos 2 perguntas no FAQ
    - Presença de links para fontes e guias confiáveis
    - Presença de conteúdo prático e acionável com utilidade para o lar
    """
    if not isinstance(post, dict):
        return False, "Payload não é um dicionário válido"

    html = str(post.get("html", "")).strip()
    title = str(post.get("title", "")).strip()

    if not title:
        return False, "Título do artigo ausente"

    # 1. Contagem de palavras do corpo
    clean_text = re.sub(r"<[^>]+>", " ", html)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    words = [w.lower() for w in re.findall(r"\b[a-zA-Z]{2,}\b", clean_text)]
    word_count = len(words)

    if word_count < 380:
        return False, f"Artigo muito superficial: {word_count} palavras (mínimo exigido: 380)"

    # 2. Presença do tópico no título ou corpo
    t_tokens = [t.lower() for t in re.findall(r"\b[a-zA-Z]{3,}\b", topic_name)]
    lower_title = title.lower()
    lower_body = clean_text.lower()
    found_topic = any(tok in lower_title or tok in lower_body for tok in t_tokens)

    if not found_topic and topic_name.lower() not in lower_title and topic_name.lower() not in lower_body:
        return False, f"Tópico focal '{topic_name}' ausente no título e corpo"

    # 3. Ausência de relatos pessoais autobiográficos fictícios
    for pattern in FICTITIOUS_FIRST_PERSON_PATTERNS:
        if re.search(pattern, clean_text, flags=re.IGNORECASE):
            return False, f"Artigo contém relato pessoal fictício em 1ª pessoa proibido: '{pattern}'"

    # 4. Ausência de promessas de cura proibidas
    for pattern in FORBIDDEN_CURE_PATTERNS:
        if re.search(pattern, clean_text, flags=re.IGNORECASE):
            return False, f"Artigo contém alegação de cura perigosa proibida: '{pattern}'"

    # 5. Marcadores temáticos de home & living
    found_home_markers = sum(1 for kw in HOME_INDICATOR_KEYWORDS if kw in words)
    if found_home_markers < 3:
        return False, f"Artigo sem vocabulário temático suficiente sobre casa/estilo de vida (apenas {found_home_markers} termos encontrados)"

    # 6. Variedade lexical
    meaningful_words = [w for w in words if len(w) >= 4]
    if meaningful_words:
        unique_ratio = len(set(meaningful_words)) / len(meaningful_words)
        if unique_ratio < 0.35:
            return False, f"Artigo superficial com vocabulário repetitivo (variedade lexical: {unique_ratio:.2f} < 0.35)"

    # 7. FAQs
    faq = post.get("faq")
    if not isinstance(faq, list) or len(faq) < 2:
        return False, "Artigo deve conter FAQ estruturada com pelo menos 2 perguntas"

    # 8. Links para fontes e guias confiáveis
    if not AUTHORITY_RESOURCE_PATTERN.search(html):
        return False, "Artigo deve conter pelo menos um link direto e clicável para fontes ou guias confiáveis (The Spruce, Architectural Digest, Better Homes & Gardens, Bob Vila)"

    # 9. Verificação de conteúdo prático e acionável
    found_action_markers = sum(1 for kw in ACTIONABLE_INDICATOR_KEYWORDS if kw in words)
    if found_action_markers < 3 and "<div class='quick-win'>" not in html and "<div class=\"quick-win\">" not in html:
        return False, "Artigo sem conteúdo acionável ou orientações práticas suficientes para o leitor"

    # 10. Validação crítica de promessa numérica no título
    from .editorial_audit import validate_numerical_promise
    num_check = validate_numerical_promise(title, html)
    if num_check["has_numerical_promise"] and not num_check["fulfilled"]:
        return (
            False,
            f"Promessa numérica no título não cumprida: título promete {num_check['promised_count']} itens, "
            f"mas apenas {num_check['delivered_count']} foram entregues no conteúdo",
        )

    # 11. Segurança doméstica (ex.: químicos em embalagens de alimentos, plantas tóxicas como pet-safe)
    from .title_content_audit import _UNSAFE_HOUSEHOLD_PATTERNS
    for pat, msg in _UNSAFE_HOUSEHOLD_PATTERNS:
        if pat.search(clean_text):
            return False, msg

    return True, ""


# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

def _normalize_faq(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    items: list[dict[str, str]] = []
    for item in raw[:8]:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        answer = str(item.get("answer", "")).strip()
        if question and answer:
            items.append({"question": question, "answer": answer})
    return items


def _clean_slug(raw: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in raw)
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned.strip("-")[:80]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _trim_at_word_boundary(text: str, max_chars: int) -> str:
    normalized = _normalize_whitespace(text)
    if len(normalized) <= max_chars:
        return normalized
    trimmed = normalized[: max_chars + 1].rsplit(" ", 1)[0]
    return trimmed if trimmed else normalized[:max_chars].strip()


def _stable_template_index(seed: str, size: int) -> int:
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    hashed = int(digest[:8], 16)
    spread = sum(ord(ch) for ch in seed)
    return (hashed + spread) % size


def _build_pin_title(title: str, slug: str, meta_description: str, tag: str) -> str:
    normalized_title = _normalize_whitespace(title)
    if 40 <= len(normalized_title) <= 70:
        return normalized_title

    keyword = _trim_at_word_boundary(normalized_title, 38)
    benefit_hint = _trim_at_word_boundary(meta_description or f"smart {tag.replace('-', ' ')} ideas", 32)
    templates = [
        "Smart Home Ideas: {keyword}",
        "A Simpler Way to {keyword}",
        "Transform Your Home With {keyword}",
        "Easy Home Projects: {keyword}",
        "Small Space Solutions: {keyword}",
        "Your Weekend Guide to {keyword}",
        "The Complete Guide to {keyword}",
        "How to Actually Master {keyword}",
        "Declutter & Organize: {keyword}",
        "Better {tag} Starts Here: {keyword}",
        "Design Inspiration: {keyword}",
        "Your 10-Minute Reset for {keyword}",
    ]
    idx = _stable_template_index(slug or normalized_title, len(templates))
    candidate = templates[idx].format(keyword=keyword.lower(), tag=tag.replace("-", " "))
    if len(candidate) < 40:
        candidate = _normalize_whitespace(f"{candidate}: {benefit_hint}")
    return _trim_at_word_boundary(candidate, 70)


_DUP_WORD_RE = re.compile(r"\b(\w+)(\s+\1\b)+", re.IGNORECASE)
_LEADING_LABEL_RE = re.compile(r"^\s*(question|tip|guide)\s*:\s*", re.IGNORECASE)


def _cleanup_pin_description(text: str, cta: str) -> str:
    text = _normalize_whitespace(text)
    text = _LEADING_LABEL_RE.sub("", text).strip()

    lower = text.lower()
    pos = lower.find(" based on ")
    if pos != -1:
        text = text[:pos].rstrip()
        if not text.endswith((".", "?", "!")):
            text += "."

    while True:
        new = _DUP_WORD_RE.sub(r"\1", text)
        if new == text:
            break
        text = new

    text = text.replace("?.", "?").replace(".?", "?")
    text = re.sub(r"\.\.+", ".", text)
    text = re.sub(r"\?\?+", "?", text)
    text = re.sub(r"!!+", "!", text)

    cta_clean = cta.strip().rstrip(".!?")
    for variant in ["Save this", "Try this today", "Read the full guide"]:
        variant_clean = variant.strip().rstrip(".!?")
        text = re.sub(rf"\s*{re.escape(variant_clean)}[.!?]\s*$", "", text, flags=re.IGNORECASE).rstrip()

    if not text.endswith((".", "?", "!")):
        text += "."
    text = text.rstrip() + f" {cta_clean}."

    return _normalize_whitespace(text)


def _build_pin_description(title: str, slug: str, tag: str, meta_description: str, html: str) -> str:
    del title
    tag_phrase = tag.replace("-", " ")
    base_topic = _trim_at_word_boundary(_normalize_whitespace(meta_description).lower(), 54)
    if not base_topic:
        base_topic = _trim_at_word_boundary(f"your {tag_phrase} space", 54)

    specificity = ["this weekend", "in 15 minutes", "on a budget", "step-by-step", "in small spaces", "for everyday living", "with smart storage", "starting today"]
    ctas = [
        "Tap to read the full guide and save for later",
        "Click to see every idea and save this pin",
        "Read the step-by-step tips and save to your board",
        "Tap for the full checklist and pin for later",
        "Get the full room breakdown and save this guide",
    ]

    seed = slug or meta_description or tag

    templates = [
        "Looking to refresh your space? This {specific} guide helps you elevate {topic} with practical solutions.",
        "Need inspiration for {tag}? Try this {specific} approach to create a clean, functional home you love.",
        "Struggling to make {topic} work in real life? Use this {specific} layout to keep things organized and stylish.",
        "If you want to upgrade your {tag}, this breakdown focuses on practical, beautiful ideas for busy households {specific}.",
        "When home organization feels overwhelming, {topic} needs a simpler plan. Start with this {specific} method.",
        "Looking for a practical home reset? This {specific} strategy helps you improve {tag} with minimal effort.",
        "Skip the guesswork in {tag}. This {specific} guide shows you exactly what works best for {topic}.",
        "Want a more inviting home with less clutter? This {specific} idea for {tag} is designed for everyday comfort.",
        "Practical and timeless tips for {tag}: this {specific} breakdown of {topic} gives you tools you can use immediately.",
    ]

    idx = _stable_template_index(seed, len(templates))
    specific = specificity[_stable_template_index(f"{seed}-specific", len(specificity))]
    cta = ctas[_stable_template_index(f"{seed}-cta", len(ctas))]

    template_text = templates[idx].format(topic=base_topic, tag=tag_phrase, specific=specific, cta=cta)
    description = _cleanup_pin_description(template_text, cta)
    description = _trim_at_word_boundary(description, 260)

    if len(description) < 140:
        extra = "Simple, beautiful ideas crafted for everyday living."
        cta_sentence = f" {cta.strip().rstrip('.!?')}."
        if description.endswith(cta_sentence):
            base = description[: -len(cta_sentence)].rstrip()
            if not base.endswith((".", "?", "!")):
                base += "."
            description = _trim_at_word_boundary(f"{base} {extra} {cta.strip().rstrip('.!?')}.", 260)
        else:
            description = _trim_at_word_boundary(f"{description} {extra}", 260)

        description = _cleanup_pin_description(description, cta)
        description = _trim_at_word_boundary(description, 260)

    return description
