from __future__ import annotations

import json
import logging
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

LOG = logging.getLogger(__name__)

_SYSTEM_HTML_FILES = {
    "index.html",
    "about.html",
    "404.html",
    "google6133bcf6ce3a132f.html",
}

_EXCLUDED_HEADING_KEYWORDS = (
    "in this article",
    "helpful resources",
    "recommended reading",
    "practical daily action",
    "quick spatial styling hack",
    "editorial transparency",
    "share & explore",
    "frequently asked",
    "faq",
    "key takeaways",
    "inside the space",
    "more from",
)

_AWKWARD_TITLE_PATTERNS = [
    (re.compile(r"^\s*stop overcomplicating\b", re.IGNORECASE), "Título inicia com prefixo artificial ('Stop Overcomplicating')."),
    (re.compile(r"^\s*struggling with\b", re.IGNORECASE), "Título inicia com padrão genérico ('Struggling with')."),
    (re.compile(r"\b(zendaya|tom holland|celebrity|million home)\b", re.IGNORECASE), "Título de notícia/celebridade desalinhado do posicionamento evergreen de casa e lifestyle."),
    (re.compile(r"\b(cyber monday|black friday|prime day)\b", re.IGNORECASE), "Título promocional sazonal efêmero que perde relevância fora da data."),
    (re.compile(r"\b(she|he|her|his|i|my)\b", re.IGNORECASE), "Título usa narrativa pessoal em 1ª/3ª pessoa em vez de foco prático no leitor."),
]

_AI_CLICHE_PATTERNS = [
    r"\bdelve into\b",
    r"\bin today'?s fast-paced world\b",
    r"\btapestry of\b",
    r"\btestament to\b",
    r"\bunlock the secrets\b",
    r"\bgame[- ]changer\b",
    r"\blook no further\b",
    r"\bwithout further ado\b",
    r"\bwhen it comes to\b",
    r"\btransformative journey\b",
    r"\bseamlessly\b",
    r"\belevate your\b",
]

# Detecta números que prometem uma quantidade de itens no título, ignorando preços ($10), anos (1929),
# multiplicadores (100x), medidas (15-minute, 10-inch) e porcentagens (30%).
_PROMISE_NUMBER_RE = re.compile(
    r"(?<![\$\d.])\b(\d{1,3})\b(?!\s*(?:x\b|%|percent\b|million\b|billion\b|-?minute\b|-?hour\b|-?day\b|-?inch\b|-?foot\b|-?ft\b|s\b))",
    re.IGNORECASE,
)

_PROMISE_CONTEXT_WORDS = (
    "best",
    "ideas",
    "ways",
    "tips",
    "tricks",
    "items",
    "gifts",
    "hacks",
    "steps",
    "solutions",
    "mistakes",
    "rules",
    "habits",
    "reasons",
    "products",
    "tools",
    "upgrades",
    "essentials",
    "swaps",
    "picks",
    "things",
    "guides",
    "projects",
    "fixes",
    "plants",
    "recipes",
)


def extract_promised_item_count(title: str) -> int | None:
    """
    Identifica promessa numérica explícita de lista/quantidade no título
    (ex.: '44 Best Cozy Gifts', '15 Smart Towel Storage Ideas', '7 Ways...').
    Ignora valores monetários ($10), anos (1929), multiplicadores (100x) e medidas.
    """
    clean_title = (title or "").strip()
    if not clean_title:
        return None

    for match in _PROMISE_NUMBER_RE.finditer(clean_title):
        num = int(match.group(1))
        if num < 2 or num > 200:
            continue
        if 1900 <= num <= 2099:
            continue

        # Verifica contexto próximo ao número (ex.: 'Top 10 ...', '15 Smart ... Ideas')
        after = clean_title[match.end(): match.end() + 45].lower()
        before = clean_title[max(0, match.start() - 20): match.start()].lower()
        window = f"{before} {after}"
        if any(re.search(rf"\b{re.escape(ctx)}\b", window) for ctx in _PROMISE_CONTEXT_WORDS):
            return num
    return None


def _strip_auto_and_footer_sections(article_soup: BeautifulSoup | Tag) -> BeautifulSoup:
    """Clona o fragmento do artigo removendo galerias auto-injetadas, fontes e blocos auxiliares."""
    cloned = BeautifulSoup(str(article_soup), "html.parser")

    # Remove comentários AUTO_MEDIA_START..END no HTML bruto antes se necessário; aqui remove classes auxiliares
    for selector in (
        ".editorial-bento",
        ".toc",
        ".editorial-carousel",
        ".inline-editorial-figure",
        ".scientific-sources",
        ".editorial-notice",
        ".sidebar-share",
        ".more-journal",
    ):
        for node in cloned.select(selector):
            node.decompose()

    # Remove bloco "Recommended Reading" e sua <ul> imediatamente subsequente
    for h3 in cloned.find_all(["h2", "h3"]):
        if "recommended reading" in h3.get_text(" ", strip=True).lower():
            nxt = h3.find_next_sibling()
            if nxt and nxt.name in {"ul", "ol"}:
                nxt.decompose()
            h3.decompose()

    return cloned


def extract_main_body_html(raw_html: str) -> tuple[str, str, str]:
    """
    Extrai (title_tag, h1_text, main_body_html) de uma página HTML publicada.
    Preserva os blocos editoriais do corpo e remove carrosséis automáticos.
    """
    soup = BeautifulSoup(raw_html, "html.parser")
    title_tag = soup.title.get_text(" ", strip=True) if soup.title else ""
    h1_el = soup.find("h1")
    h1_text = h1_el.get_text(" ", strip=True) if h1_el else ""

    marker_match = re.search(
        r"<!--\s*ARTICLE_BODY_START\s*-->(.*?)<!--\s*ARTICLE_BODY_END\s*-->",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if marker_match:
        body_raw = marker_match.group(1)
    else:
        main_el = soup.select_one("article.post-main") or soup.find("main") or soup.body or soup
        body_raw = str(main_el)

    # Remove bloco AUTO_MEDIA_START..END injetado automaticamente pelo renderizador
    body_raw = re.sub(
        r"<!--\s*AUTO_MEDIA_START\s*-->.*?<!--\s*AUTO_MEDIA_END\s*-->",
        "",
        body_raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return title_tag, h1_text, body_raw.strip()


def count_distinct_recommendations(body_html: str) -> dict[str, Any]:
    """
    Conta itens/recomendações distintas no corpo HTML do artigo.
    Considera títulos numerados, seções H2/H3 substantivas, itens de <ol> e itens descritivos em <ul>.
    """
    soup = BeautifulSoup(body_html or "", "html.parser")
    clean_soup = _strip_auto_and_footer_sections(soup)

    numbered_headings: list[str] = []
    substantive_headings: list[str] = []
    for heading in clean_soup.find_all(["h2", "h3"]):
        text = heading.get_text(" ", strip=True)
        low = text.lower()
        if not text or any(ex in low for ex in _EXCLUDED_HEADING_KEYWORDS):
            continue
        if heading.find_parent(class_="quick-win"):
            continue
        substantive_headings.append(text)
        if re.match(r"^\s*(?:#?\d{1,3}[\.\):\-]|item\s+\d+|idea\s+\d+|tip\s+\d+|step\s+\d+)", low):
            numbered_headings.append(text)

    ordered_items: list[str] = []
    for ol in clean_soup.find_all("ol"):
        for li in ol.find_all("li", recursive=False):
            txt = li.get_text(" ", strip=True)
            if len(txt.split()) >= 3:
                ordered_items.append(txt)

    bullet_items: list[str] = []
    for ul in clean_soup.find_all("ul"):
        for li in ul.find_all("li", recursive=False):
            txt = li.get_text(" ", strip=True)
            if len(txt.split()) >= 4:
                bullet_items.append(txt)

    # Se houver cabeçalhos numerados explícitos, eles representam a lista principal;
    # caso contrário, combina cabeçalhos de itens ou bullets descritivos.
    if numbered_headings:
        # Se um artigo tiver poucos H2s e muitos bullets sob eles, considera o maior sinal estruturado
        distinct_count = max(len(numbered_headings), len(ordered_items))
        if len(bullet_items) >= len(numbered_headings) * 2 and len(numbered_headings) <= 6:
            distinct_count = max(distinct_count, len(bullet_items))
    elif ordered_items:
        distinct_count = len(ordered_items)
    elif len(bullet_items) >= len(substantive_headings):
        distinct_count = len(bullet_items)
    else:
        distinct_count = len(substantive_headings)

    return {
        "distinct_item_count": distinct_count,
        "numbered_headings_count": len(numbered_headings),
        "substantive_headings_count": len(substantive_headings),
        "ordered_list_items_count": len(ordered_items),
        "bullet_items_count": len(bullet_items),
    }


def validate_numerical_promise(title: str, body_html: str) -> dict[str, Any]:
    """
    Valida se uma promessa numérica no título (ex.: '44 Best Cozy Gifts')
    é efetivamente entregue no conteúdo do artigo.
    """
    promised = extract_promised_item_count(title)
    counts = count_distinct_recommendations(body_html)
    delivered = counts["distinct_item_count"]

    if promised is None:
        return {
            "has_numerical_promise": False,
            "promised_count": None,
            "delivered_count": delivered,
            "fulfilled": True,
            "shortfall": 0,
            "counts": counts,
        }

    fulfilled = delivered >= promised
    shortfall = max(0, promised - delivered)
    return {
        "has_numerical_promise": True,
        "promised_count": promised,
        "delivered_count": delivered,
        "fulfilled": fulfilled,
        "shortfall": shortfall,
        "counts": counts,
    }


def _detect_repetitive_phrases(text: str, n: int = 4) -> list[str]:
    words = re.findall(r"\b[a-z0-9']+\b", text.lower())
    if len(words) < n * 3:
        return []
    ngrams = [" ".join(words[i: i + n]) for i in range(len(words) - n + 1)]
    counts = Counter(ngrams)
    repeated = [phrase for phrase, freq in counts.items() if freq >= 3]
    return repeated[:10]


def _extract_faq_count(raw_html: str, clean_soup: BeautifulSoup) -> int:
    for raw_ld in re.findall(
        r"<script\s+type=['\"]application/ld\+json['\"]>(.*?)</script>",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        try:
            payload = json.loads(raw_ld)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and payload.get("@type") == "FAQPage":
            main_entity = payload.get("mainEntity")
            if isinstance(main_entity, list):
                return len(main_entity)

    faq_headings = [
        h for h in clean_soup.find_all(["h2", "h3"])
        if "?" in h.get_text(" ", strip=True)
    ]
    return len(faq_headings)


def audit_article_html(
    slug: str,
    raw_html: str,
    post_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Audita um único artigo HTML publicado e gera score (0-100) e recomendações acionáveis."""
    title_tag, h1_text, body_raw = extract_main_body_html(raw_html)
    meta_title = str((post_meta or {}).get("title") or h1_text or title_tag).strip()
    effective_title = h1_text or meta_title

    body_soup = BeautifulSoup(body_raw, "html.parser")
    clean_soup = _strip_auto_and_footer_sections(body_soup)

    headings = [
        {
            "level": h.name,
            "text": h.get_text(" ", strip=True),
        }
        for h in clean_soup.find_all(["h2", "h3"])
        if h.get_text(" ", strip=True)
    ]

    plain_text = re.sub(r"\s+", " ", clean_soup.get_text(" ", strip=True)).strip()
    words = [w.lower() for w in re.findall(r"\b[a-zA-Z]{2,}\b", plain_text)]
    word_count = len(words)

    meaningful_words = [w for w in words if len(w) >= 4]
    lexical_diversity = round(len(set(meaningful_words)) / len(meaningful_words), 3) if meaningful_words else 0.0

    issues: list[dict[str, str]] = []
    recommendations: list[str] = []
    score = 100

    # 1. Promessa numérica
    num_check = validate_numerical_promise(effective_title, body_raw)
    if num_check["has_numerical_promise"] and not num_check["fulfilled"]:
        promised = num_check["promised_count"]
        delivered = num_check["delivered_count"]
        ratio = delivered / max(promised, 1)
        penalty = 35 if ratio < 0.5 else 22
        score -= penalty
        issues.append({
            "code": "UNFULFILLED_NUMERICAL_PROMISE",
            "severity": "high",
            "detail": f"Título promete {promised} itens, mas o corpo entrega apenas {delivered} recomendações distintas.",
        })
        recommendations.append(
            f"Expandir o artigo para incluir todos os {promised} itens distintos prometidos ou ajustar o título para refletir os {delivered} itens reais."
        )

    # 2. Título enganoso / mismatch / posicionamento
    if h1_text and meta_title and h1_text.lower() != meta_title.lower():
        score -= 8
        issues.append({
            "code": "TITLE_H1_MISMATCH",
            "severity": "medium",
            "detail": f"Divergência entre H1 ('{h1_text}') e título em posts.json ('{meta_title}').",
        })
        recommendations.append("Alinhar H1, tag <title> e título em posts.json para consistência editorial e de SEO.")

    for pattern, msg in _AWKWARD_TITLE_PATTERNS:
        if pattern.search(effective_title):
            score -= 10
            issues.append({
                "code": "TITLE_POSITIONING_ISSUE",
                "severity": "medium",
                "detail": msg,
            })
            recommendations.append(f"Reescrever o título '{effective_title}' para um formato evergreen, claro e orientado ao leitor dos EUA.")

    # Verifica se termos principais do título aparecem no corpo/headings
    title_tokens = [
        t for t in re.findall(r"\b[a-z]{4,}\b", effective_title.lower())
        if t not in {"best", "that", "this", "with", "your", "from", "guide", "ideas", "home", "make"}
    ]
    if title_tokens:
        body_lower = plain_text.lower()
        covered_tokens = sum(1 for t in title_tokens if t in body_lower)
        if covered_tokens / len(title_tokens) < 0.4:
            score -= 15
            issues.append({
                "code": "MISLEADING_TITLE_CONTENT_GAP",
                "severity": "high",
                "detail": "Baixa correspondência entre palavras-chave principais do título e o corpo do artigo.",
            })
            recommendations.append("Garantir que os tópicos prometidos no título sejam abordados explicitamente nos H2 e parágrafos introdutórios.")

    # 3. Seções ausentes e profundidade
    missing_sections: list[str] = []
    if word_count < 450:
        score -= 20
        issues.append({
            "code": "THIN_CONTENT",
            "severity": "high",
            "detail": f"Conteúdo curto ({word_count} palavras; recomendado >= 600).",
        })
        recommendations.append("Aprofundar as seções com instruções práticas, medidas, materiais e critérios de escolha (mínimo 600 palavras).")
    elif word_count < 600:
        score -= 8
        issues.append({
            "code": "SHALLOW_DEPTH",
            "severity": "low",
            "detail": f"Artigo abaixo da meta ideal de profundidade ({word_count} palavras < 600).",
        })
        recommendations.append("Expandir exemplos práticos e detalhes de implementação para superar 600 palavras.")

    if not body_soup.select_one(".myth-fact"):
        missing_sections.append("myth-fact")
    if not body_soup.select_one(".quick-win"):
        missing_sections.append("quick-win")
    if not body_soup.find("blockquote"):
        missing_sections.append("blockquote")
    if not body_soup.select_one(".scientific-sources"):
        missing_sections.append("scientific-sources")

    faq_count = _extract_faq_count(raw_html, clean_soup)
    if faq_count < 2:
        missing_sections.append("faq")

    if missing_sections:
        score -= min(18, len(missing_sections) * 5)
        issues.append({
            "code": "MISSING_EDITORIAL_SECTIONS",
            "severity": "medium",
            "detail": f"Seções estruturais ausentes: {', '.join(missing_sections)}.",
        })
        recommendations.append(f"Adicionar os blocos editoriais ausentes ({', '.join(missing_sections)}) para padronizar a experiência e os dados estruturados.")

    # 4. Conteúdo repetitivo
    heading_texts = [h["text"].lower() for h in headings]
    if len(heading_texts) != len(set(heading_texts)):
        score -= 10
        issues.append({
            "code": "DUPLICATE_HEADINGS",
            "severity": "medium",
            "detail": "Existem subtítulos repetidos no corpo do artigo.",
        })
        recommendations.append("Diferenciar os subtítulos duplicados para evitar redundância estrutural.")

    if lexical_diversity < 0.36:
        score -= 12
        issues.append({
            "code": "LOW_LEXICAL_DIVERSITY",
            "severity": "medium",
            "detail": f"Diversidade lexical baixa ({lexical_diversity:.2f} < 0.36), indicando repetição de vocabulário.",
        })
        recommendations.append("Substituir frases repetidas por vocabulário específico de materiais, dimensões e uso real.")

    repeated_phrases = _detect_repetitive_phrases(plain_text)
    if len(repeated_phrases) >= 3:
        score -= 8
        issues.append({
            "code": "REPETITIVE_PHRASES",
            "severity": "low",
            "detail": f"Frases de 4 palavras repetidas >=3 vezes: {', '.join(repeated_phrases[:4])}.",
        })
        recommendations.append("Revisar parágrafos para eliminar expressões repetitivas.")

    # 5. Linguagem genérica de IA
    ai_hits: list[str] = []
    for pat in _AI_CLICHE_PATTERNS:
        matches = re.findall(pat, plain_text, flags=re.IGNORECASE)
        if matches:
            ai_hits.append(f"{matches[0]} ({len(matches)}x)")
    if len(ai_hits) >= 2:
        score -= min(15, len(ai_hits) * 4)
        issues.append({
            "code": "GENERIC_AI_LANGUAGE",
            "severity": "medium",
            "detail": f"Expressões genéricas típicas de IA detectadas: {', '.join(ai_hits[:5])}.",
        })
        recommendations.append("Editar o texto para tom editorial humano, removendo clichês como 'elevate your' ou 'seamlessly'.")

    from .title_content_audit import audit_title_content_consistency

    faq_items_extracted = [
        {"question": h.get_text(" ", strip=True), "answer": "Answered in FAQ section."}
        for h in clean_soup.find_all(["h2", "h3"])
        if "?" in h.get_text(" ", strip=True)
    ]
    primary_keyword = str((post_meta or {}).get("primary_keyword") or "").strip()
    if not primary_keyword:
        primary_keyword = re.sub(r"^\d+\s+", "", effective_title).strip().lower()
        primary_keyword = " ".join(primary_keyword.split()[:5])

    raw_intent = str((post_meta or {}).get("search_intent") or "").strip().lower()
    if not raw_intent:
        if any(w in effective_title.lower() for w in ("best ", "compare", "vs ", "buying guide", "gifts")):
            raw_intent = "commercial_investigation"
        else:
            raw_intent = "informational"

    consistency = audit_title_content_consistency(
        post={
            "slug": slug,
            "title": effective_title,
            "html": body_raw,
            "faq": faq_items_extracted,
            "primary_keyword": primary_keyword,
        },
        brief={
            "topic_name": str((post_meta or {}).get("tag") or "").replace("-", " "),
            "primary_keyword": primary_keyword,
            "search_intent": raw_intent,
            "title": effective_title,
            "suggested_word_range": {"min": 600, "technical_fallback_min": 600},
        },
        client=None,
    )

    final_score = max(0, min(100, score))
    has_high_issue = any(item["severity"] == "high" for item in issues)
    needs_update = final_score < 75 or has_high_issue or consistency["decision"] in {"TARGETED_REWRITE", "REJECTED"}
    priority = (
        "high"
        if (final_score < 60 or has_high_issue or bool(consistency["critical_failures"]))
        else ("medium" if needs_update else "low")
    )

    combined_recommendations = list(
        dict.fromkeys(recommendations + consistency.get("suggested_corrections", []))
    )

    return {
        "slug": slug,
        "article_slug": slug,
        "url": f"/{slug}",
        "tag": str((post_meta or {}).get("tag") or "").strip(),
        "date": str((post_meta or {}).get("date") or "").strip(),
        "article_title": effective_title,
        "title_tag": title_tag,
        "h1": h1_text,
        "catalog_title": meta_title,
        "primary_keyword": primary_keyword,
        "search_intent": raw_intent,
        "headings": headings,
        "word_count": word_count,
        "lexical_diversity": lexical_diversity,
        "faq_count": faq_count,
        "missing_sections": missing_sections,
        "numerical_promise": num_check,
        "ai_cliches_found": ai_hits,
        "repetitive_phrases": repeated_phrases,
        "editorial_quality_score": final_score,
        "consistency_score": consistency["consistency_score"],
        "scoring_dimensions": {
            "title_promise_fulfillment": consistency["title_promise_fulfillment"],
            "search_intent_alignment": consistency["search_intent_alignment"],
            "topical_relevance": consistency["topical_relevance"],
            "content_completeness": consistency["content_completeness"],
            "practical_usefulness": consistency["practical_usefulness"],
        },
        "critical_failures": consistency["critical_failures"],
        "warnings": consistency["warnings"],
        "suggested_corrections": consistency["suggested_corrections"],
        "final_decision": consistency["decision"],
        "needs_update": needs_update,
        "update_priority": priority,
        "issues": issues,
        "recommendations": combined_recommendations,
    }


def record_pipeline_audit_decision(
    report_path: Path,
    slug: str,
    title: str,
    primary_keyword: str,
    search_intent: str,
    audit_result: dict[str, Any],
    published: bool,
    rewrite_attempts: int = 0,
    rejection_reason: str = "",
) -> dict[str, Any]:
    """
    Registra o resultado da auditoria de consistência de um artigo recém-gerado
    (publicado ou rejeitado) em generated/reports/editorial_audit.json sem alterar artigos antigos.
    """
    existing: dict[str, Any] = {}
    if report_path.exists():
        try:
            loaded = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except json.JSONDecodeError:
            existing = {}

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "article_slug": slug,
        "article_title": title,
        "primary_keyword": primary_keyword,
        "search_intent": search_intent,
        "consistency_score": audit_result.get("consistency_score", 0),
        "scoring_dimensions": {
            "title_promise_fulfillment": audit_result.get("title_promise_fulfillment", 0),
            "search_intent_alignment": audit_result.get("search_intent_alignment", 0),
            "topical_relevance": audit_result.get("topical_relevance", 0),
            "content_completeness": audit_result.get("content_completeness", 0),
            "practical_usefulness": audit_result.get("practical_usefulness", 0),
        },
        "critical_failures": list(audit_result.get("critical_failures") or []),
        "warnings": list(audit_result.get("warnings") or []),
        "suggested_corrections": list(audit_result.get("suggested_corrections") or []),
        "final_decision": audit_result.get("decision", "REJECTED"),
        "published": published,
        "rewrite_attempts": rewrite_attempts,
        "rejection_reason": rejection_reason,
    }

    recent = list(existing.get("pipeline_recent_audits") or [])
    recent.insert(0, entry)
    existing["pipeline_recent_audits"] = recent[:100]
    existing["last_pipeline_audit_at"] = entry["timestamp"]

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def run_editorial_audit(
    docs_dir: Path,
    report_path: Path | None = None,
) -> dict[str, Any]:
    """
    Executa auditoria editorial completa sobre todos os artigos publicados em `docs/`
    sem modificar nenhum arquivo publicado (abordagem review-first).
    """
    posts_path = docs_dir / "posts.json"
    posts_meta_by_slug: dict[str, dict[str, Any]] = {}
    if posts_path.exists():
        try:
            raw_posts = json.loads(posts_path.read_text(encoding="utf-8"))
            if isinstance(raw_posts, list):
                for item in raw_posts:
                    if isinstance(item, dict) and item.get("slug"):
                        posts_meta_by_slug[str(item["slug"])] = item
        except json.JSONDecodeError as exc:
            LOG.warning("[EditorialAudit] Falha ao ler posts.json: %s", exc)

    results: list[dict[str, Any]] = []
    for html_file in sorted(docs_dir.glob("*.html")):
        if html_file.name in _SYSTEM_HTML_FILES or html_file.name.startswith(("google", "pinterest-")):
            continue
        slug = html_file.stem
        raw_html = html_file.read_text(encoding="utf-8", errors="replace")
        audit_entry = audit_article_html(slug, raw_html, posts_meta_by_slug.get(slug))
        results.append(audit_entry)

    results.sort(key=lambda r: (not r["needs_update"], r["editorial_quality_score"], r["slug"]))

    scores = [r["editorial_quality_score"] for r in results]
    consistency_scores = [r["consistency_score"] for r in results]
    articles_needing_update = [r for r in results if r["needs_update"]]
    unfulfilled_promises = [
        r["slug"] for r in results
        if r["numerical_promise"]["has_numerical_promise"] and not r["numerical_promise"]["fulfilled"]
    ]
    decision_counts: dict[str, int] = {}
    issue_counter: Counter[str] = Counter()
    for r in results:
        dec = str(r.get("final_decision") or "REJECTED")
        decision_counts[dec] = decision_counts.get(dec, 0) + 1
        for iss in r.get("issues", []):
            if iss.get("code"):
                issue_counter[str(iss["code"])] += 1

    preserved_pipeline_audits: list[dict[str, Any]] = []
    if report_path is not None and report_path.exists():
        try:
            prev = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(prev, dict) and isinstance(prev.get("pipeline_recent_audits"), list):
                preserved_pipeline_audits = prev["pipeline_recent_audits"]
        except json.JSONDecodeError:
            pass

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "review_only",
        "summary": {
            "total_articles_audited": len(results),
            "average_editorial_score": round(sum(scores) / len(scores), 2) if scores else 0.0,
            "average_consistency_score": round(sum(consistency_scores) / len(consistency_scores), 2) if consistency_scores else 0.0,
            "articles_requiring_update": len(articles_needing_update),
            "high_priority_updates": sum(1 for r in articles_needing_update if r["update_priority"] == "high"),
            "unfulfilled_numerical_promises_count": len(unfulfilled_promises),
            "unfulfilled_numerical_promises_slugs": unfulfilled_promises,
            "critical_failures_count": sum(1 for r in results if r.get("critical_failures")),
            "decisions_breakdown": decision_counts,
            "recurring_quality_problems": [
                {"issue_code": code, "occurrences": count}
                for code, count in issue_counter.most_common(10)
            ],
        },
        "articles": results,
    }
    if preserved_pipeline_audits:
        report["pipeline_recent_audits"] = preserved_pipeline_audits

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        LOG.info("[EditorialAudit] Relatório salvo em %s (%d artigos auditados)", report_path, len(results))

    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    repo_root = Path(__file__).resolve().parents[2]
    docs_dir = repo_root / "docs"
    report_path = repo_root / "generated" / "reports" / "editorial_audit.json"
    report = run_editorial_audit(docs_dir=docs_dir, report_path=report_path)
    print(json.dumps(report["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
