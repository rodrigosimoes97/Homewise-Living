from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

from .pinterest_performance import PinterestPerformanceTracker
from .topics import Topic

LOG = logging.getLogger(__name__)

SEARCH_INTENTS = [
    "how_to",
    "list",
    "checklist",
    "tips",
    "mistakes",
    "guide",
    "routine",
]

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "for", "with", "this",
    "that", "your", "from", "how", "to", "of", "in", "on", "at",
    "is", "it", "my", "me", "i", "you", "we", "be", "do", "get",
    "can", "more", "less", "what", "why", "when", "which", "make",
    "feel", "start", "try", "stop", "build", "help", "keep", "give",
    "about", "into", "their", "will", "our", "all", "so", "up", "may",
    "could", "should", "has", "have", "had", "was", "were", "are",
    "been", "being", "does", "did", "new", "find", "finds", "by",
    "overcomplicating", "struggling", "actually", "really", "turned",
    "boring", "controversial", "lifesaver", "things", "stuff", "just",
    "instead", "replaced", "didn", "wasn", "isn", "don", "won", "didn't",
}

_GENERIC_TITLE_PREFIXES = [
    "build a better week with",
    "feel better faster:",
    "a simpler way to",
    "what to do this week:",
    "small changes, real results:",
    "your practical plan for",
    "the busy person's guide to",
    "how to actually master",
    "stop struggling with",
    "ready for a change?",
    "your 5-minute reset for",
    "better ",
]

_GENERIC_DESC_PREFIXES = [
    "most people make these",
    "your no-nonsense guide to",
    "not sure what works for",
    "build a consistent",
    "use this simple",
    "get science-backed",
    "struggling to get results with",
    "feeling overwhelmed lately",
    "having trouble making",
    "if you cannot seem to keep up with",
    "tired of generic advice about",
    "stop overcomplicating",
]

US_PINTEREST_BOARDS: dict[str, str] = {
    "home-organization": "Home Organization & Storage Solutions",
    "kitchen": "Kitchen Essentials & Organization",
    "decor": "Home Decor & Interior Styling",
    "garden": "Gardening & Outdoor Living",
    "home-office": "Home Office & Smart Living",
    "pets": "Pet-Friendly Home Ideas",
}


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _trim_at_word_boundary(text: str, max_chars: int) -> str:
    normalized = _normalize_whitespace(text)
    if len(normalized) <= max_chars:
        return normalized
    trimmed = normalized[: max_chars + 1].rsplit(" ", 1)[0]
    return trimmed if trimmed else normalized[:max_chars].strip()


def _stable_hash_index(seed: str, size: int) -> int:
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    hashed = int(digest[:8], 16)
    spread = sum(ord(ch) for ch in seed)
    return (hashed + spread) % max(size, 1)


def _is_generic_fallback_title(title: str) -> bool:
    low = title.lower().strip()
    return any(low.startswith(p) for p in _GENERIC_TITLE_PREFIXES)


def _is_generic_fallback_description(desc: str) -> bool:
    low = desc.lower().strip()
    return any(low.startswith(p) for p in _GENERIC_DESC_PREFIXES)


def extract_core_topic_phrase(topic_name: str, title: str = "") -> str:
    _BAD_ENDINGS = {
        "and", "or", "the", "a", "an", "for", "with", "to", "in", "of", "on", "at", "by", "that", "this", "my", "your",
    }
    raw_topic = _normalize_whitespace(topic_name).lower()
    topic_words = [w for w in re.findall(r"\b[a-z]{3,}\b", raw_topic) if w not in STOPWORDS]

    if 2 <= len(topic_words) <= 4:
        phrase = " ".join(topic_words)
        if not any(phrase.endswith(f" {end}") for end in _BAD_ENDINGS):
            return phrase

    if 1 <= len(topic_words) <= 2:
        return raw_topic

    if title:
        raw_title = _normalize_whitespace(title).lower()
        title_words = [w for w in re.findall(r"\b[a-z]{3,}\b", raw_title) if w not in STOPWORDS]
        for n in (3, 2):
            for i in range(len(title_words) - n + 1):
                candidate_words = title_words[i: i + n]
                if candidate_words[-1] not in _BAD_ENDINGS:
                    return " ".join(candidate_words)

    return _trim_at_word_boundary(topic_name.lower(), 30)


def detect_search_intent(
    title: str,
    topic_name: str = "",
    tag: str = "",
    html: str = "",
    performance_tracker: PinterestPerformanceTracker | None = None,
) -> str:
    text_to_check = f"{title} {topic_name}".lower()

    mistake_exact = [
        "mistake", "mistakes", "wrong", "avoid", "ruin", "ruining",
        "worst", "problem", "problems", "cluttered", "clutter",
        "overwhelmed", "warning",
    ]
    mistake_compound = ["what not to do", "stop doing", "common mistakes"]
    if any(phrase in text_to_check for phrase in mistake_compound):
        return "mistakes"
    if any(re.search(rf"\b{re.escape(w)}\b", text_to_check) for w in mistake_exact):
        return "mistakes"

    if re.search(r"\b(how to|how i|how you|ways? to|step by step|step-by-step)\b", text_to_check):
        return "how_to"

    checklist_patterns = ["checklist", "tracker", "action plan", "step-by-step", "system", "declutter plan"]
    if any(phrase in text_to_check for phrase in checklist_patterns):
        return "checklist"

    routine_phrases = ["routine", "schedule", "daily habit", "cleaning schedule", "weekend project"]
    if any(phrase in text_to_check for phrase in routine_phrases):
        return "routine"

    tip_patterns = ["tips", "tip", "hacks", "tricks", "secrets", "ideas", "quick wins"]
    if any(re.search(rf"\b{re.escape(w)}\b", text_to_check) for w in tip_patterns):
        return "tips"

    if re.search(r"\b\d+\b", text_to_check) or re.search(r"\b(items|products|swaps|ideas|types|ways|pieces)\b", text_to_check):
        return "list"

    guide_patterns = ["guide", "blueprint", "ultimate", "master", "deep dive", "overview", "makeover"]
    if any(re.search(rf"\b{re.escape(w)}\b", text_to_check) for w in guide_patterns):
        return "guide"

    if performance_tracker:
        historical_intent = performance_tracker.get_best_intent_for_tag(tag)
        if historical_intent and historical_intent in SEARCH_INTENTS:
            return historical_intent

    tag_defaults: dict[str, str] = {
        "home-organization": "checklist",
        "kitchen": "tips",
        "decor": "list",
        "garden": "guide",
        "home-office": "how_to",
        "pets": "tips",
    }
    return tag_defaults.get(tag, "guide")


AUTHENTIC_US_PINTEREST_KEYWORDS: dict[str, list[str]] = {
    "home-organization": [
        "home organization ideas",
        "decluttering tips",
        "closet organization",
        "pantry organization hacks",
        "storage solutions for small spaces",
        "cleaning and organizing",
    ],
    "kitchen": [
        "kitchen organization",
        "kitchen essentials",
        "small kitchen storage",
        "kitchen gadgets",
        "meal prep tools",
        "pantry organization",
    ],
    "decor": [
        "home decor ideas",
        "interior styling tips",
        "living room ideas",
        "bedroom makeover",
        "aesthetic room decor",
        "cozy home vibes",
    ],
    "garden": [
        "beginner gardening tips",
        "indoor plants care",
        "patio decor ideas",
        "container gardening",
        "herb garden indoors",
        "backyard landscape ideas",
    ],
    "home-office": [
        "home office setup",
        "desk organization ideas",
        "ergonomic home office",
        "productivity space",
        "smart home devices",
        "cable management ideas",
    ],
    "pets": [
        "pet friendly home ideas",
        "dog room ideas",
        "cat safe house plants",
        "pet organization storage",
        "pet friendly furniture",
        "living with pets tips",
    ],
}


def generate_search_keywords(
    topic_name: str,
    title: str,
    tag: str,
    intent: str,
    primary_keyword: str = "",
    article_keywords: str = "",
) -> list[str]:
    tag_clean = tag.replace("-", " ").strip().lower()
    core = (primary_keyword or "").strip().lower()
    if not core:
        core = extract_core_topic_phrase(topic_name, title)

    candidates: list[str] = []

    def _add_candidate(cand: str) -> None:
        c = re.sub(r"[^\w\s-]", "", cand).strip().lower()
        c = _normalize_whitespace(c)
        words = c.split()
        if 2 <= len(words) <= 5 and c not in candidates:
            candidates.append(c)

    if article_keywords:
        for kw in article_keywords.split(","):
            _add_candidate(kw)

    if core and 2 <= len(core.split()) <= 4:
        _add_candidate(core)

    pool = AUTHENTIC_US_PINTEREST_KEYWORDS.get(tag, AUTHENTIC_US_PINTEREST_KEYWORDS["home-organization"])
    for kw in pool:
        _add_candidate(kw)

    intent_modifiers = {
        "how_to": [f"how to organize {tag_clean}", f"diy {tag_clean} ideas"],
        "list": [f"best {tag_clean} ideas", f"{tag_clean} essentials list"],
        "checklist": [f"{tag_clean} checklist", f"step by step {tag_clean}"],
        "tips": [f"{tag_clean} tips and tricks", f"smart {tag_clean} hacks"],
        "mistakes": [f"{tag_clean} mistakes to avoid", f"{tag_clean} organizing mistakes"],
        "guide": [f"{tag_clean} beginner guide", f"complete {tag_clean} makeover"],
        "routine": [f"daily {tag_clean} routine", f"weekend {tag_clean} project"],
    }
    for mod in intent_modifiers.get(intent, []):
        _add_candidate(mod)

    return candidates[:8]


def build_pinterest_title(
    title: str,
    topic_name: str,
    tag: str,
    intent: str,
    primary_keyword: str = "",
) -> str:
    clean_title = _normalize_whitespace(title)

    if 40 <= len(clean_title) <= 70 and not _is_generic_fallback_title(clean_title):
        return clean_title

    if len(clean_title) > 70:
        trimmed = _trim_at_word_boundary(clean_title, 70)
        if 40 <= len(trimmed) <= 70 and not _is_generic_fallback_title(trimmed):
            return trimmed

    tag_clean = tag.replace("-", " ").title()
    core = _trim_at_word_boundary(
        primary_keyword.title() if primary_keyword else topic_name.title(), 35
    )
    seed = f"{title}-{topic_name}-{intent}"

    intent_title_templates: dict[str, list[str]] = {
        "how_to": [
            "How to Elevate Your {tag} Step-by-Step",
            "A Realistic Way to Organize Your {tag}",
            "How to Master {tag} Without Clutter",
        ],
        "list": [
            "The Best {tag} Ideas for a Better Home",
            "Top Inspiring {tag} Ideas to Try Today",
            "Key {tag} Swaps That Transform Your Space",
        ],
        "checklist": [
            "The Ultimate Weekend {tag} Checklist",
            "A Simple {tag} Action Plan for Any Home",
            "Your Complete {tag} Organizing Checklist",
        ],
        "tips": [
            "Practical {tag} Tips That Actually Work",
            "Smart Home & {tag} Hacks for Busy Days",
            "Simple {tag} Habits for a Clutter-Free Home",
        ],
        "mistakes": [
            "Common {tag} Mistakes and How to Fix Them",
            "Stop Making These Everyday {tag} Mistakes",
            "Hidden {tag} Organizing Mistakes to Avoid",
        ],
        "guide": [
            "The Complete Beginner's Guide to {tag}",
            "Everything You Need to Know About {tag}",
            "Your Practical Blueprint for Better {tag}",
        ],
        "routine": [
            "A Simple {tag} Routine That Keeps Order",
            "Realistic {tag} Habits for Modern Homes",
            "The 15-Minute Home Reset for {tag}",
        ],
    }

    templates = intent_title_templates.get(intent, intent_title_templates["guide"])
    idx = _stable_hash_index(seed, len(templates))
    template = templates[idx]

    candidate = template.format(core=core, tag=tag_clean)
    candidate = _trim_at_word_boundary(candidate, 70)

    if len(candidate) < 40:
        candidate = f"{candidate} ({tag_clean} Ideas)"
        candidate = _trim_at_word_boundary(candidate, 70)

    return candidate


def _has_click_cta(text: str) -> bool:
    low = (text or "").lower()
    return bool(re.search(r"\b(tap|click|read|see|view|get|check|visit|discover all|explore all)\b", low))


def _has_save_cta(text: str) -> bool:
    low = (text or "").lower()
    return bool(re.search(r"\b(save|pin|bookmark)\b", low))


def ensure_click_save_cta(description: str, intent: str, primary_keyword: str = "") -> str:
    """
    Garante que toda descrição de Pin (mesmo vinda do Gemini) tenha gancho + CTA explícito
    de CLIQUE e SAVE dentro da janela de 140-260 caracteres.
    """
    clean = _normalize_whitespace(description)
    if not clean:
        return clean

    has_click = _has_click_cta(clean)
    has_save = _has_save_cta(clean)
    if has_click and has_save and 140 <= len(clean) <= 260:
        return clean

    cta_by_intent = {
        "how_to": "Tap to read the full step-by-step guide & save for later!",
        "list": "Tap to see all the ideas & save this pin to your board!",
        "checklist": "Click to get the full checklist & save for your project!",
        "tips": "Tap to read every tip & save this pin for later!",
        "mistakes": "Click to see all fixes & save this guide for later!",
        "guide": "Tap to read the full guide & save this pin for later!",
        "routine": "Click to get the full routine & save to your board!",
    }
    if has_save and not has_click:
        cta = {
            "how_to": "Tap to read the full step-by-step guide!",
            "list": "Tap to view all ideas on the blog!",
            "checklist": "Click to grab the full printable checklist!",
            "tips": "Tap to read all the practical tips inside!",
            "mistakes": "Click to see the full fixes inside!",
            "guide": "Tap to read the full guide on the blog!",
            "routine": "Click to get the full daily routine!",
        }.get(intent, "Tap to read the full guide on the blog!")
    elif has_click and not has_save:
        cta = "Save this pin for your next home refresh!"
    else:
        cta = cta_by_intent.get(intent, "Tap to read the full guide & save for later!")

    # Remove reticências ou pontuação solta antes de anexar o CTA
    max_body = 260 - len(cta) - 1
    body = clean
    if len(body) > max_body:
        # Tenta cortar na última frase completa que caiba
        sentences = re.split(r"(?<=[.!?])\s+", body)
        kept: list[str] = []
        for s in sentences:
            candidate = " ".join(kept + [s]).strip()
            if len(candidate) <= max_body:
                kept.append(s)
            else:
                break
        if kept and len(" ".join(kept)) >= 75:
            body = " ".join(kept)
        else:
            body = _trim_at_word_boundary(body, max_body).rstrip(",;:-")

    if body and not body.endswith((".", "!", "?")):
        body += "."

    combined = _normalize_whitespace(f"{body} {cta}")
    if len(combined) > 260:
        combined = _trim_at_word_boundary(combined, 260)
    if len(combined) < 140 and primary_keyword:
        extra = f" Practical {primary_keyword} ideas for everyday homes."
        if len(combined) + len(extra) <= 260:
            combined = _normalize_whitespace(f"{body}{extra} {cta}")
    return combined


def extract_article_highlights(html: str, max_items: int = 3) -> list[str]:
    """Extrai até 3 tópicos curtos reais dos H2 do corpo do artigo para preview visual no Pin."""
    if not html:
        return []
    body_match = re.search(
        r"<!--\s*ARTICLE_BODY_START\s*-->(.*?)<!--\s*ARTICLE_BODY_END\s*-->",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    scoped_html = body_match.group(1) if body_match else html
    headings = re.findall(r"<h2[^>]*>(.*?)</h2>", scoped_html, flags=re.IGNORECASE | re.DOTALL)
    ignored = {
        "helpful resources", "recommended reading", "frequently asked questions",
        "faq", "conclusion", "final thoughts", "common dilemma",
        "key takeaways", "in this article", "table of contents", "quick summary",
    }
    highlights: list[str] = []
    _dangling = {"with", "for", "and", "or", "the", "a", "an", "in", "on", "to", "of", "by", "from", "into"}
    for raw_h in headings:
        text = _normalize_whitespace(re.sub(r"<[^>]+>", "", raw_h))
        text = re.sub(r"^\d+[.)]\s*", "", text).strip()
        low = text.lower()
        if not text or any(ig in low for ig in ignored):
            continue
        if ":" in text and len(text.split(":", 1)[1].strip()) >= 12:
            text = text.split(":", 1)[1].strip()
        for sep in (" with ", " for ", " using ", " without "):
            if sep in text.lower():
                idx = text.lower().index(sep)
                left = text[:idx].strip()
                if len(left) >= 16:
                    text = left
                    break
        short = _trim_at_word_boundary(text, 44)
        words = short.split()
        while len(words) > 2 and words[-1].lower().strip(",:-") in _dangling:
            words.pop()
        short = " ".join(words).rstrip(",:-")
        if 8 <= len(short) <= 46 and short not in highlights:
            highlights.append(short)
        if len(highlights) >= max_items:
            break
    return highlights


def build_overlay_copy(
    pin_title: str,
    article_title: str,
    pin_type: str,
    primary_keyword: str,
    html: str = "",
    raw_sub_pin: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Gera texto visual curto e escaneável (overlay_headline, overlay_subtitle, cta_text, preview_bullets)
    separado do título SEO longo, focado em curiosidade, Saves e Outbound Clicks.
    """
    sub = raw_sub_pin or {}
    highlights = extract_article_highlights(html, max_items=3)

    # 1. Headline visual (até 62 chars, preservando a frase completa sem cortes bruscos)
    raw_hl = _normalize_whitespace(str(sub.get("overlay_headline") or ""))
    if 16 <= len(raw_hl) <= 62:
        overlay_headline = raw_hl
    else:
        hl_candidate = _normalize_whitespace(pin_title)
        for prefix in (
            "Step-by-Step Guide:",
            "The Complete Beginner's Guide to",
            "Everything You Need to Know About",
        ):
            if hl_candidate.lower().startswith(prefix.lower()) and len(hl_candidate) > 54:
                stripped = hl_candidate[len(prefix):].strip(" :-")
                if len(stripped) >= 20:
                    hl_candidate = stripped
                    break
        if len(hl_candidate) > 64:
            if ":" in hl_candidate and 20 <= len(hl_candidate.split(":", 1)[0].strip()) <= 60:
                hl_candidate = hl_candidate.split(":", 1)[0].strip()
            else:
                hl_candidate = _trim_at_word_boundary(hl_candidate, 60)
        overlay_headline = hl_candidate

    # 2. Subtítulo de curiosidade/preview (sem repetir os bullets)
    raw_sub = _normalize_whitespace(str(sub.get("overlay_subtitle") or ""))
    if 20 <= len(raw_sub) <= 68:
        overlay_subtitle = raw_sub
    else:
        kw_tokens = [
            w for w in re.findall(r"\b[a-z]+\b", (primary_keyword or "").lower())
            if w not in {"avoid", "common", "inspiring", "try", "fix", "fixes", "stop", "tired", "easy", "best"}
        ]
        kw_label = " ".join(kw_tokens[:3]).strip() or "home living"
        default_subs = {
            "educational": f"Practical {kw_label} steps you can try this weekend",
            "problem_solution": "Skip the guesswork — see simple, lasting room fixes",
            "seo_search": f"Curated {kw_label} ideas & smart layout tips",
        }
        overlay_subtitle = _trim_at_word_boundary(
            default_subs.get(pin_type, "Practical tips, styling & storage ideas inside"),
            64,
        )

    # 3. CTA de ação voltado para CLIQUE DE SAÍDA (Outbound Click)
    raw_cta = _normalize_whitespace(str(sub.get("cta_text") or "")).upper()
    if 10 <= len(raw_cta) <= 28:
        cta_text = raw_cta
    else:
        num_match = re.search(r"\b(\d+)\b", f"{pin_title} {article_title}")
        num_str = num_match.group(1) if num_match else ""
        if pin_type == "educational":
            cta_text = "READ FULL GUIDE"
        elif pin_type == "problem_solution":
            cta_text = f"SEE ALL {num_str} FIXES" if num_str else "SEE THE FIXES"
        else:
            cta_text = f"VIEW ALL {num_str} IDEAS" if num_str else "VIEW ALL IDEAS"

    return {
        "overlay_headline": overlay_headline,
        "overlay_subtitle": overlay_subtitle,
        "cta_text": cta_text,
        "preview_bullets": highlights,
    }


def build_pinterest_description(
    title: str,
    meta_description: str,
    tag: str,
    intent: str,
    primary_keyword: str,
    html: str = "",
) -> str:
    tag_clean = tag.replace("-", " ").strip()
    clean_meta = _normalize_whitespace(meta_description)

    intent_ctas: dict[str, str] = {
        "how_to": "Tap to read the full step-by-step guide & save for later!",
        "list": "Tap to see all the ideas & save this pin to your board!",
        "checklist": "Click to get the full checklist & save for your project!",
        "tips": "Tap to read every tip & save this pin for later!",
        "mistakes": "Click to see all fixes & save this guide for later!",
        "guide": "Tap to read the full guide & save this pin for later!",
        "routine": "Click to get the full routine & save to your board!",
    }
    cta = intent_ctas.get(intent, "Tap to read the full guide & save this pin for later!")

    if 80 <= len(clean_meta) <= 190:
        base = clean_meta.rstrip(".!?")
        combined = f"{base}. {cta}"
        if 140 <= len(combined) <= 260:
            return combined

    intent_descriptions: dict[str, str] = {
        "how_to": f"Looking for simple, realistic ways to upgrade your {tag_clean}? Discover practical steps designed for everyday living and beautiful homes. {cta}",
        "list": f"Explore the best aesthetic and practical {tag_clean} ideas to transform your space. Smart tips with zero fluff. {cta}",
        "checklist": f"Use this practical {tag_clean} checklist to organize your space without the overwhelm. Perfect for busy households. {cta}",
        "tips": f"Get functional {tag_clean} tips that actually fit your home and routine. Realistic ideas that make a noticeable difference. {cta}",
        "mistakes": f"Are you making common {tag_clean} mistakes without realizing it? Discover what to avoid and what actually works for lasting order. {cta}",
        "guide": f"Your practical, inspiring guide to {tag_clean}. Real solutions and styling ideas designed for everyday living. {cta}",
        "routine": f"Build a consistent {tag_clean} system that keeps your home organized effortlessly. Start small and enjoy a calmer space. {cta}",
    }

    desc = intent_descriptions.get(
        intent,
        f"Discover practical, inspiring {tag_clean} ideas designed for modern living. Simple solutions for a home you love. {cta}",
    )
    desc = _normalize_whitespace(desc)
    if len(desc) > 260:
        desc = _trim_at_word_boundary(desc, 260)
        if not desc.endswith((".", "!", "?")):
            desc = desc.rstrip() + "."

    if len(desc) < 140:
        desc = _trim_at_word_boundary(f"{desc} Smart ideas for a better home and everyday comfort.", 260)

    return desc


def generate_pinterest_seo(
    topic: "Topic | str",
    article_data: dict[str, Any],
    performance_tracker: PinterestPerformanceTracker | None = None,
) -> dict[str, Any]:
    from .topics import Topic as _Topic
    topic_name = topic.name if isinstance(topic, _Topic) else str(topic)
    topic_tag = topic.tag if isinstance(topic, _Topic) else ""
    tag = article_data.get("tag") or topic_tag or "home-organization"
    title = article_data.get("title", "")
    html = article_data.get("html", "")
    meta_desc = article_data.get("meta_description", "")

    intent = detect_search_intent(
        title=title,
        topic_name=topic_name,
        tag=tag,
        html=html,
        performance_tracker=performance_tracker,
    )

    primary_kw = extract_core_topic_phrase(topic_name, title)

    keywords_list = generate_search_keywords(
        topic_name=topic_name,
        title=title,
        tag=tag,
        intent=intent,
        primary_keyword=primary_kw,
        article_keywords=article_data.get("pin_keywords", ""),
    )
    keywords_csv = ", ".join(keywords_list)
    secondary_kws = [kw for kw in keywords_list if kw != primary_kw][:4]

    gemini_pin_title = _normalize_whitespace(article_data.get("pin_title", ""))
    if 40 <= len(gemini_pin_title) <= 70 and not _is_generic_fallback_title(gemini_pin_title):
        pin_title = gemini_pin_title
    else:
        pin_title = build_pinterest_title(
            title=gemini_pin_title or title,
            topic_name=topic_name,
            tag=tag,
            intent=intent,
            primary_keyword=primary_kw,
        )

    gemini_pin_desc = _normalize_whitespace(article_data.get("pin_description", ""))
    if 140 <= len(gemini_pin_desc) <= 260 and not _is_generic_fallback_description(gemini_pin_desc):
        pin_description = ensure_click_save_cta(gemini_pin_desc, intent, primary_kw)
    else:
        pin_description = build_pinterest_description(
            title=title,
            meta_description=meta_desc,
            tag=tag,
            intent=intent,
            primary_keyword=primary_kw,
            html=html,
        )

    board = US_PINTEREST_BOARDS.get(tag, "Home Organization & Storage Solutions")

    seo_result = {
        "intent": intent,
        "primary_keyword": primary_kw,
        "secondary_keywords": secondary_kws,
        "pin_title": pin_title,
        "pin_description": pin_description,
        "keywords": keywords_csv,
        "keywords_list": keywords_list,
        "board": board,
    }

    return seo_result


def _pin_title_matches_article_promises(
    pin_title: str,
    article_title: str,
    article_html: str,
    primary_kw: str,
) -> bool:
    """Garante que o título do Pin não prometa mais itens do que o artigo entrega e reflita o tema."""
    from .editorial_audit import extract_promised_item_count, validate_numerical_promise

    pin_num = extract_promised_item_count(pin_title)
    if pin_num is not None:
        article_num = extract_promised_item_count(article_title)
        if article_num is not None and pin_num > article_num:
            return False
        if article_html:
            delivered = int(validate_numerical_promise(article_title, article_html).get("delivered_count") or 0)
            if delivered > 0 and pin_num > delivered:
                return False

    subject_tokens = {
        w.lower()
        for w in re.findall(r"\b[a-z]{4,}\b", f"{article_title} {primary_kw}".lower())
        if w.lower() not in STOPWORDS
    }
    if subject_tokens:
        pin_low = pin_title.lower()
        if not any(tok in pin_low or (tok.endswith("s") and tok[:-1] in pin_low) for tok in subject_tokens):
            return False
    return True


def _build_pin_variant(
    *,
    pin_type: str,
    intent: str,
    slot_index: int,
    utm_content: str,
    raw_sub: dict[str, Any],
    fallback_title: str,
    fallback_meta: str,
    topic_name: str,
    article_title: str,
    article_html: str,
    tag: str,
    primary_kw: str,
    board: str,
    default_keywords: str,
) -> dict[str, Any]:
    keywords_list = generate_search_keywords(
        topic_name=topic_name,
        title=article_title,
        tag=tag,
        intent=intent,
        primary_keyword=primary_kw,
        article_keywords=raw_sub.get("pin_keywords", default_keywords),
    )
    raw_title = _normalize_whitespace(raw_sub.get("pin_title", ""))
    if (
        40 <= len(raw_title) <= 70
        and not _is_generic_fallback_title(raw_title)
        and _pin_title_matches_article_promises(raw_title, article_title, article_html, primary_kw)
    ):
        pin_title = raw_title
    else:
        pin_title = build_pinterest_title(
            title=fallback_title,
            topic_name=topic_name,
            tag=tag,
            intent=intent,
            primary_keyword=primary_kw,
        )

    raw_desc = _normalize_whitespace(raw_sub.get("pin_description", ""))
    if 140 <= len(raw_desc) <= 260 and not _is_generic_fallback_description(raw_desc):
        pin_desc = ensure_click_save_cta(raw_desc, intent, primary_kw)
    else:
        pin_desc = build_pinterest_description(
            title=article_title,
            meta_description=fallback_meta,
            tag=tag,
            intent=intent,
            primary_keyword=primary_kw,
            html=article_html,
        )
        pin_desc = ensure_click_save_cta(pin_desc, intent, primary_kw)

    overlay = build_overlay_copy(
        pin_title=pin_title,
        article_title=article_title,
        pin_type=pin_type,
        primary_keyword=primary_kw,
        html=article_html,
        raw_sub_pin=raw_sub,
    )

    return {
        "pin_type": pin_type,
        "intent": intent,
        "primary_keyword": primary_kw,
        "pin_title": pin_title,
        "pin_description": pin_desc,
        "overlay_headline": overlay["overlay_headline"],
        "overlay_subtitle": overlay["overlay_subtitle"],
        "cta_text": overlay["cta_text"],
        "preview_bullets": overlay["preview_bullets"],
        "keywords": ", ".join(keywords_list),
        "keywords_list": keywords_list,
        "board": board,
        "slot_index": slot_index,
        "utm_content": utm_content,
    }


def generate_triple_pins(
    topic: "Topic | str",
    article_data: dict[str, Any],
    performance_tracker: PinterestPerformanceTracker | None = None,
    editorial_brief: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    del performance_tracker  # reservado para ponderação futura
    from .topics import Topic as _Topic
    topic_name = topic.name if isinstance(topic, _Topic) else str(topic)
    topic_tag = topic.tag if isinstance(topic, _Topic) else ""
    tag = article_data.get("tag") or topic_tag or "home-organization"
    title = article_data.get("title", "")
    html = article_data.get("html", "")
    meta_desc = article_data.get("meta_description", "")
    brief_pk = str((editorial_brief or {}).get("primary_keyword") or "").strip().lower()
    primary_kw = brief_pk or extract_core_topic_phrase(topic_name, title)
    board = US_PINTEREST_BOARDS.get(tag, "Home Organization & Storage Solutions")
    default_kws = article_data.get("pin_keywords", "")

    gemini_edu = article_data.get("pin_educational") if isinstance(article_data.get("pin_educational"), dict) else {}
    gemini_prob = article_data.get("pin_problem_solution") if isinstance(article_data.get("pin_problem_solution"), dict) else {}
    gemini_seo = article_data.get("pin_seo_search") if isinstance(article_data.get("pin_seo_search"), dict) else {}

    tag_title = tag.replace("-", " ").title()
    kw_title = primary_kw.title() if primary_kw else ""

    specs = [
        (
            "educational",
            "guide",
            0,
            "pin_educational",
            gemini_edu,
            f"The Practical Guide to {kw_title}" if kw_title else title,
            meta_desc,
        ),
        (
            "problem_solution",
            "mistakes",
            2,
            "pin_problem_solution",
            gemini_prob,
            f"Common {kw_title} Mistakes and How to Fix Them" if kw_title else f"Common {tag_title} Mistakes and How to Avoid Them",
            f"Avoid frustrating home mistakes with {primary_kw}. Learn what commonly goes wrong and simple proven solutions.",
        ),
        (
            "seo_search",
            "list",
            4,
            "pin_seo_search",
            gemini_seo,
            f"Practical {kw_title} Ideas for Everyday Homes" if kw_title else f"Top {tag_title} Ideas for Everyday Living",
            meta_desc,
        ),
    ]

    return [
        _build_pin_variant(
            pin_type=pin_type,
            intent=intent,
            slot_index=slot_index,
            utm_content=utm_content,
            raw_sub=raw_sub,
            fallback_title=fallback_title,
            fallback_meta=fallback_meta,
            topic_name=topic_name,
            article_title=title,
            article_html=html,
            tag=tag,
            primary_kw=primary_kw,
            board=board,
            default_keywords=default_kws,
        )
        for pin_type, intent, slot_index, utm_content, raw_sub, fallback_title, fallback_meta in specs
    ]
