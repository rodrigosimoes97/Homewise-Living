from __future__ import annotations

import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import load_settings
from .content import (
    generate_article,
    normalize_tag,
    rewrite_article_targeted,
    validate_article_quality,
)
from .editorial_audit import record_pipeline_audit_decision
from .editorial_brief import build_editorial_brief, validate_editorial_brief
from .gemini_client import GeminiClient
from .images import (
    create_pinterest_image,
    fetch_gallery_images,
    fetch_hero_image,
    fetch_pin_portrait_images,
)
from .pinterest_api import create_pin
from .pinterest_drafts import write_draft_pack, PINTEREST_BEST_HOURS_US
from .site import publish_post
from .state import load_state, save_state
from .titles import _local_title_hint
from .title_content_audit import (
    audit_title_content_consistency,
    validate_factual_and_safety,
)
from .topics import pick_topic, Topic, PRIORITY_TAGS
from .duplicate_checker import DuplicateChecker, normalize_slug
from .trend_research import (
    build_keyword_opportunities_database,
    classify_search_intent,
    get_trending_topics,
    is_intent_satisfied_by_existing,
)
from .internal_links import detect_keyword_cannibalization, get_related_internal_links
from .product_catalog import pick_verified_offer
from .pinterest_performance import PinterestPerformanceTracker
from .pinterest_seo import generate_pinterest_seo, generate_triple_pins

LOG = logging.getLogger(__name__)
MAX_REWRITE_ATTEMPTS = 2


def _setup_logging(repo_root: Path) -> None:
    log_dir = repo_root / "generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
        handlers=[
            logging.FileHandler(log_dir / "system.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    # Suprime logs excessivos de bibliotecas terceiras
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
    logging.getLogger("transformers").setLevel(logging.ERROR)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    logging.getLogger("google").setLevel(logging.WARNING)
    logging.getLogger("google.auth").setLevel(logging.WARNING)
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)


def _log_to_file(repo_root: Path, filename: str, message: str) -> None:
    log_dir = repo_root / "generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    with open(log_dir / filename, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat()} - {message}\n")


def _validate_quality(post: dict[str, Any], topic_name: str) -> tuple[bool, str]:
    """Executa a validação editorial e científica avançada do artigo."""
    return validate_article_quality(post, topic_name)


def generate_and_validate_article_slot(
    client: GeminiClient,
    topic: Topic,
    title_hint: str,
    mode: str,
    offer: dict[str, Any] | None,
    editorial_brief: dict[str, Any],
    checker: Any,
    audit_report_path: Path | None = None,
    use_semantic_audit: bool = True,
    existing_posts: list[dict[str, Any]] | None = None,
    defer_index: bool = False,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str]:
    """
    Executa geração guiada pelo Editorial Brief, auditoria título-conteúdo,
    validação factual/segurança, validação SEO/JSON e no máximo 2 reescritas direcionadas.
    Retorna (post_aprovado_ou_None, ultimo_audit_result, motivo_rejeicao).
    """
    candidate = generate_article(
        client,
        topic,
        title_hint,
        mode,
        offer,
        editorial_brief=editorial_brief,
        validate_strict=False,
    )
    candidate["tag"] = normalize_tag(candidate.get("tag", "")) or normalize_tag(topic.tag) or "home-organization"

    audit_client = client if use_semantic_audit else None
    rewrite_attempts = 0
    last_audit: dict[str, Any] | None = None

    while True:
        is_valid, quality_msg = _validate_quality(candidate, topic.name)
        factual = validate_factual_and_safety(candidate, mode=mode, verified_offer=offer)
        audit = audit_title_content_consistency(
            post=candidate,
            brief=editorial_brief,
            client=audit_client,
            mode=mode,
            verified_offer=offer,
        )
        last_audit = audit

        if isinstance(checker, DuplicateChecker):
            dup_detail = checker.check_candidate(
                title=candidate["title"],
                meta_description=candidate["meta_description"],
                html_content=candidate["html"],
                slug=str(candidate.get("slug") or ""),
                existing_posts=existing_posts,
            )
            dup_status = str(dup_detail["status"])
            dup_score = float(dup_detail["score"])
            dup_reason = str(dup_detail.get("reason") or "")
        else:
            dup_status, dup_score = checker.check_similarity(
                candidate["title"], candidate["meta_description"], candidate["html"]
            )
            dup_reason = ""

        if dup_status == "BLOCK":
            score_pct = dup_score * 100 if dup_score <= 1.0 else dup_score
            reason = (
                f"Artigo descartado por duplicidade/similaridade excessiva "
                f"({dup_reason or f'sobreposição: {score_pct:.1f}%'})"
            )
            if audit_report_path is not None:
                record_pipeline_audit_decision(
                    report_path=audit_report_path,
                    slug=str(candidate.get("slug") or ""),
                    title=str(candidate.get("title") or ""),
                    primary_keyword=str(editorial_brief.get("primary_keyword") or ""),
                    search_intent=str(editorial_brief.get("search_intent") or "informational"),
                    audit_result=audit,
                    published=False,
                    rewrite_attempts=rewrite_attempts,
                    rejection_reason=reason,
                )
            return None, audit, reason

        needs_rewrite = (
            not is_valid
            or not factual["passed"]
            or audit["decision"] in {"TARGETED_REWRITE", "REJECTED"}
            or bool(audit["critical_failures"])
            or dup_status == "REWRITE"
        )

        if not needs_rewrite:
            if not defer_index:
                checker.add_to_index(
                    candidate["title"], candidate["slug"], candidate["meta_description"], candidate["html"]
                )
            if audit_report_path is not None:
                record_pipeline_audit_decision(
                    report_path=audit_report_path,
                    slug=str(candidate.get("slug") or ""),
                    title=str(candidate.get("title") or ""),
                    primary_keyword=str(editorial_brief.get("primary_keyword") or ""),
                    search_intent=str(editorial_brief.get("search_intent") or "informational"),
                    audit_result=audit,
                    published=True,
                    rewrite_attempts=rewrite_attempts,
                )
            return candidate, audit, ""

        if rewrite_attempts >= MAX_REWRITE_ATTEMPTS:
            reasons: list[str] = []
            if not is_valid:
                reasons.append(quality_msg)
            if not factual["passed"]:
                reasons.extend(factual["critical_issues"])
            reasons.extend(audit.get("critical_failures") or [])
            if not reasons:
                if dup_status == "REWRITE":
                    reasons.append(dup_reason or f"Sobreposição moderada persistente ({dup_score * 100:.1f}%)")
                else:
                    reasons.append(
                        f"Consistency score {audit['consistency_score']}/100 ({audit['decision']}) após {rewrite_attempts} reescritas"
                    )
            rejection_reason = "; ".join(dict.fromkeys(reasons))
            if audit_report_path is not None:
                record_pipeline_audit_decision(
                    report_path=audit_report_path,
                    slug=str(candidate.get("slug") or ""),
                    title=str(candidate.get("title") or ""),
                    primary_keyword=str(editorial_brief.get("primary_keyword") or ""),
                    search_intent=str(editorial_brief.get("search_intent") or "informational"),
                    audit_result=audit,
                    published=False,
                    rewrite_attempts=rewrite_attempts,
                    rejection_reason=rejection_reason,
                )
            return None, audit, rejection_reason

        rewrite_attempts += 1
        LOG.info(
            "[TargetedRewrite %d/%d] Revisando '%s' (score=%s, decision=%s, critical=%d)",
            rewrite_attempts,
            MAX_REWRITE_ATTEMPTS,
            candidate.get("title", ""),
            audit.get("consistency_score"),
            audit.get("decision"),
            len(audit.get("critical_failures") or []),
        )
        candidate = rewrite_article_targeted(
            client=client,
            draft_post=candidate,
            topic=topic,
            mode=mode,
            offer=offer,
            editorial_brief=editorial_brief,
            audit_result=audit,
            validate_strict=False,
        )
        candidate["tag"] = normalize_tag(candidate.get("tag", "")) or normalize_tag(topic.tag) or "home-organization"


def _local_fallback_topic(
    recent_topics: list[str],
    recent_tags: list[str],
    tag_counts: dict,
    daily_topics: set[str],
    topic_rotation: dict,
    excluded_tags: set[str] | None = None,
) -> Topic:
    """Seleciona tópico localmente com base na rotação de tags e histórico."""
    return pick_topic(
        recent_topics=recent_topics,
        recent_tags=recent_tags,
        tag_counts=tag_counts,
        excluded_slugs=daily_topics,
        topic_rotation=topic_rotation,
        excluded_tags=excluded_tags,
    )


def _topic_from_trend_local(trend: str) -> Topic:
    """Converte uma trend em Topic mapeando keywords para tags conhecidas."""
    TAG_KEYWORDS: dict[str, list[str]] = {
        "home-organization": ["organize", "organization", "storage", "closet", "pantry", "declutter", "shelf", "containers"],
        "kitchen": ["kitchen", "cooking", "meal prep", "cookware", "appliance", "gadget", "countertop", "knife"],
        "decor": ["decor", "interior", "living room", "bedroom", "aesthetic", "wall art", "lighting", "styling", "rug", "curtain"],
        "garden": ["garden", "gardening", "plant", "plants", "patio", "outdoor", "balcony", "backyard", "flower", "herb"],
        "home-office": ["office", "desk", "workspace", "ergonomic", "productivity", "smart home", "monitor", "cable"],
        "pets": ["pet", "pets", "dog", "cat", "pet friendly", "puppy", "kitten"],
    }
    trend_lower = trend.lower()
    chosen_tag = "home-organization"
    for tag, keywords in TAG_KEYWORDS.items():
        if any(kw in trend_lower for kw in keywords):
            chosen_tag = tag
            break

    slug = re.sub(r"[^a-z0-9]+", "-", trend_lower).strip("-")[:50]
    return Topic(
        slug=slug,
        name=trend.title(),
        angle="practical, aesthetic, and functional home ideas for US readers",
        tag=chosen_tag,
    )


def _choose_mode(state: dict) -> str:
    runs = int(state.get("runs", 0))
    offer_runs = int(state.get("offer_runs", 0))
    if runs == 0:
        return "info"
    ratio = offer_runs / max(runs, 1)
    if ratio < 0.30:
        return "offer" if random.random() < 0.6 else "info"
    return "offer" if random.random() < 0.15 else "info"


def _pick_offer(repo_root: Path, topic_tag: str) -> dict | None:
    """Seleciona exclusivamente um produto verificado do catálogo para modo offer."""
    return pick_verified_offer(repo_root, topic_tag)


def _should_generate_today(posts_per_week: int) -> bool:
    if posts_per_week >= 7:
        return True
    return datetime.now(timezone.utc).weekday() < posts_per_week


def _write_execution_summary(
    today_str: str,
    target_posts: int,
    successful_posts: list[dict[str, Any]],
    failed_slots: list[dict[str, str]],
) -> None:
    """Gera resumo executivo detalhado no console e no GitHub Actions Step Summary."""
    banner = [
        "═══════════════════════════════════════════════════════════════",
        f"🚀 RESUMO DA EXECUÇÃO DIÁRIA — {today_str}",
        f"🎯 Meta Diária: {target_posts} post(s) | Publicados: {len(successful_posts)}/{target_posts}",
        "═══════════════════════════════════════════════════════════════",
    ]

    if successful_posts:
        banner.append("\n📝 POSTS E PINS CRIADOS COM SUCESSO:")
        for idx, item in enumerate(successful_posts, 1):
            pins_info = item.get("pins", [])
            banner.append(
                f"{idx}. Artigo: \"{item['title']}\"\n"
                f"   • Tag: {item['tag']} | Board: {item.get('board', 'Home Organization & Storage Solutions')}\n"
                f"   • Link do Artigo: {item['url']}\n"
                f"   • 3 Pins Estratégicos Gerados:"
            )
            for p in pins_info:
                banner.append(
                    f"     - [{p.get('pin_type', '').upper()}] \"{p.get('title')}\" ({p.get('publish_time')})"
                )
    else:
        banner.append("\n⚠️ Nenhum post publicado com sucesso nesta execução.")

    if failed_slots:
        banner.append("\n⚠️ OCORRÊNCIAS / TENTATIVAS QUE FALHARAM:")
        for fail in failed_slots:
            banner.append(f"• Tentativa #{fail['attempt']} (Tópico: '{fail['topic']}'): {fail['reason']}")

    banner.append("═══════════════════════════════════════════════════════════════")
    print("\n" + "\n".join(banner) + "\n")

    # Renderiza UI rica no GitHub Actions caso a variável exista
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            md_lines = [
                f"## 🚀 Resumo do Pipeline — {today_str}",
                "",
                f"- **Status da Meta:** `{len(successful_posts)}/{target_posts}` posts publicados com sucesso",
                f"- **Total de Pins Criados:** `{len(successful_posts) * 3}` pins (3 por post: Educacional, Problema/Solução, Buscas/Keywords)",
                f"- **Meta Diária Configurada:** `{target_posts}` post(s)/dia",
                "",
            ]
            if successful_posts:
                md_lines.extend([
                    "### 📝 Posts e Pins Criados",
                    "| # | Artigo | Tipo de Pin | Título do Pin | Horário (ET) |",
                    "|:---:|:---|:---:|:---|:---:|",
                ])
                for idx, item in enumerate(successful_posts, 1):
                    for p in item.get("pins", []):
                        md_lines.append(
                            f"| {idx} | [{item['title']}]({item['url']}) | `{p.get('pin_type')}` | {p.get('title')} | `{p.get('publish_time')}` |"
                        )
                md_lines.append("")

            if failed_slots:
                md_lines.extend([
                    "### ⚠️ Ocorrências / Motivos de Descarte",
                    "| Tentativa | Tópico | Motivo |",
                    "|:---:|:---|:---|",
                ])
                for fail in failed_slots:
                    md_lines.append(f"| #{fail['attempt']} | {fail['topic']} | {fail['reason']} |")
                md_lines.append("")

            with open(summary_path, "a", encoding="utf-8") as f:
                f.write("\n".join(md_lines) + "\n")
        except Exception as exc:
            LOG.warning("Falha ao salvar GITHUB_STEP_SUMMARY: %s", exc)


def main() -> None:
    settings = load_settings()
    _setup_logging(settings.repo_root)

    if not _should_generate_today(settings.posts_per_week):
        LOG.info("Pulando geração hoje para manter %s posts/semana.", settings.posts_per_week)
        return

    today = datetime.now(timezone.utc).date()
    state_path = settings.repo_root / "generated" / "state.json"
    state = load_state(state_path)

    client = GeminiClient(api_keys=settings.gemini_api_keys, model=settings.gemini_model)
    checker = DuplicateChecker(index_path=settings.repo_root / "generated" / "content_index.json")
    tracker = PinterestPerformanceTracker(storage_path=settings.repo_root / "generated" / "pinterest_performance.json")
    tracker.sync_latest_analytics_csv(settings.repo_root)

    # Pesquisa de keywords e tendências com cache (24h) para evitar custo/latência diária
    LOG.info("Carregando banco de oportunidades de palavras-chave e tendências (USA)...")
    trends: list[str] = []
    try:
        kw_db = build_keyword_opportunities_database(
            repo_root=settings.repo_root,
            use_live_sources=True,
            max_age_hours=24,
        )
        trends = [
            str(opp.get("topic_name") or "").strip()
            for opp in kw_db.get("opportunities", [])
            if opp.get("source") != "editorial_catalog"
            and not opp.get("intent_already_satisfied", False)
            and opp.get("topic_name")
        ]
        for trend in trends:
            _log_to_file(settings.repo_root, "trends.log", f"Found open trend: {trend}")
    except Exception as exc:
        LOG.warning("Falha ao carregar keyword_opportunities (fallback para get_trending_topics): %s", exc)
        try:
            trends = get_trending_topics()
        except Exception as inner_exc:
            LOG.warning("Falha ao buscar trends (não fatal): %s", inner_exc)
            trends = []

    recent_topics = list(state.get("recent_topics", []))
    recent_tags = list(state.get("recent_tags", []))
    recent_slugs = list(state.get("recent_slugs", []))
    recent_titles = list(state.get("recent_titles", []))
    tag_counts = dict(state.get("tag_counts", {}))
    topic_rotation = dict(state.get("topic_rotation", {}))
    daily_slugs: set[str] = set()
    daily_topics: set[str] = set()
    published_count = 0

    posts_json_path = settings.repo_root / "docs" / "posts.json"
    existing_posts = []
    if posts_json_path.exists():
        existing_posts = json.loads(posts_json_path.read_text(encoding="utf-8"))
    checker.sync_with_posts(existing_posts)
    exhausted_tags: set[str] = set()
    existing_slugs_set = {
        normalize_slug(str(p.get("slug") or p.get("url") or ""))
        for p in existing_posts
        if isinstance(p, dict)
    }
    existing_slugs_set.discard("")

    # Meta diária configurável (garante pelo menos 1 post por dia com resiliência de até 6 tentativas)
    target_posts = max(1, settings.posts_per_day)
    max_attempts = max(6, target_posts * 5)

    successful_posts: list[dict[str, Any]] = []
    failed_slots: list[dict[str, str]] = []

    LOG.info(
        "═══ INICIANDO RUN DIÁRIO (Meta: %d posts/dia | Até %d tentativas) ═══",
        target_posts,
        max_attempts,
    )

    attempt = 0
    while published_count < target_posts and attempt < max_attempts:
        attempt += 1
        slot_label = f"Tentativa {attempt} (Post {published_count + 1}/{target_posts})"
        LOG.info("─── %s ───", slot_label)

        mode = _choose_mode(state)

        # ── Escolhe tópico equilibrando categorias/boards ──────────────────────
        topic: Topic | None = None
        min_tag_count = min((int(tag_counts.get(t, 0)) for t in PRIORITY_TAGS), default=0)
        underrepresented_tags = {
            t for t in PRIORITY_TAGS if int(tag_counts.get(t, 0)) <= min_tag_count + 1
        }
        for trend in list(trends):
            temp_slug = re.sub(r"[^a-z0-9]+", "-", trend.lower()).strip("-")[:50]
            if temp_slug not in recent_topics and temp_slug not in daily_topics:
                candidate_topic = _topic_from_trend_local(trend)
                candidate_intent = classify_search_intent(candidate_topic.name, candidate_topic.tag)
                already_covered, _ = is_intent_satisfied_by_existing(
                    candidate_topic.name,
                    candidate_intent,
                    existing_posts,
                    tag=candidate_topic.tag,
                )
                if already_covered:
                    LOG.info("[%s] Ignorando trend '%s' — intenção '%s' já satisfeita por artigo publicado.", slot_label, trend, candidate_intent)
                    trends.remove(trend)
                    continue
                if candidate_topic.tag in underrepresented_tags:
                    LOG.info("[%s] Usando trending topic balanceado (%s): %s", slot_label, candidate_topic.tag, trend)
                    topic = candidate_topic
                    trends.remove(trend)
                    break

        if not topic:
            excluded_for_pick = set(daily_topics)
            tag_attempts: dict[str, int] = {}
            for _ in range(len(PRIORITY_TAGS) * 4):
                if len(exhausted_tags) >= len(PRIORITY_TAGS):
                    break
                candidate_fb = _local_fallback_topic(
                    recent_topics,
                    recent_tags,
                    tag_counts,
                    excluded_for_pick,
                    topic_rotation,
                    excluded_tags=exhausted_tags,
                )
                fb_intent = classify_search_intent(candidate_fb.name, candidate_fb.tag)
                covered, _ = is_intent_satisfied_by_existing(
                    candidate_fb.name, fb_intent, existing_posts, tag=candidate_fb.tag
                )
                if not covered and candidate_fb.slug not in excluded_for_pick:
                    topic = candidate_fb
                    break
                excluded_for_pick.add(candidate_fb.slug)
                tag_attempts[candidate_fb.tag] = tag_attempts.get(candidate_fb.tag, 0) + 1
                if tag_attempts[candidate_fb.tag] >= 4:
                    exhausted_tags.add(candidate_fb.tag)
                    LOG.info(
                        "[%s] Todos os tópicos fixos de '%s' já estão cobertos; avançando para próxima categoria.",
                        slot_label,
                        candidate_fb.tag,
                    )
            if not topic:
                reason = "Todos os tópicos disponíveis e tendências abertas já estão cobertos por artigos publicados."
                LOG.warning("[%s] %s", slot_label, reason)
                failed_slots.append({"attempt": str(attempt), "topic": "N/A", "reason": reason})
                break
            LOG.info("[%s] Tópico selecionado para equilíbrio de board: %s (tag: %s)", slot_label, topic.name, topic.tag)

        offer = _pick_offer(settings.repo_root, topic.tag) if mode == "offer" else None
        if mode == "offer" and offer is None:
            LOG.info("[%s] Nenhum produto verificado disponível para '%s'; alternando para modo 'info'.", slot_label, topic.tag)
            mode = "info"
        title_hint = _local_title_hint(topic)
        audit_report_path = settings.repo_root / "generated" / "reports" / "editorial_audit.json"

        try:
            # 1. Gera Editorial Brief antes de escrever o artigo
            editorial_brief = build_editorial_brief(
                topic=topic,
                title_hint=title_hint,
                mode=mode,
                offer=offer,
                repo_root=settings.repo_root,
                existing_posts=existing_posts,
                client=client,
            )

            # 2. Decide ação editorial (CREATE / UPDATE / SKIP) e verifica canibalização
            action_info = editorial_brief.get("editorial_action") or {"action": "CREATE", "reason": ""}
            cannibalization = detect_keyword_cannibalization(
                title=editorial_brief.get("title", title_hint),
                primary_keyword=editorial_brief.get("primary_keyword", topic.name),
                search_intent=editorial_brief.get("search_intent", "informational"),
                tag=topic.tag,
                existing_posts=existing_posts,
            )
            if action_info.get("action") in {"SKIP", "UPDATE"} or cannibalization["has_cannibalization"]:
                skip_reason = (
                    action_info.get("reason")
                    or f"Possível canibalização de palavra-chave com '{cannibalization['conflicting_articles'][0]['slug']}'"
                )
                LOG.info("[%s] Ação editorial=%s (%s)", slot_label, action_info.get("action", "SKIP"), skip_reason)
                daily_topics.add(topic.slug)
                failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": skip_reason})
                continue

            # 3. Valida título e outline do Editorial Brief antes da geração completa
            brief_valid, brief_issues = validate_editorial_brief(editorial_brief)
            if not brief_valid:
                # Fallback determinístico seguro sem métricas fabricadas
                editorial_brief = build_editorial_brief(
                    topic=topic,
                    title_hint=title_hint,
                    mode=mode,
                    offer=offer,
                    repo_root=settings.repo_root,
                    existing_posts=existing_posts,
                    client=None,
                )
                brief_valid, brief_issues = validate_editorial_brief(editorial_brief)
                if not brief_valid:
                    reason = f"Editorial Brief inválido: {'; '.join(brief_issues)}"
                    LOG.warning("[%s] %s", slot_label, reason)
                    failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": reason})
                    continue

            post: dict[str, Any] | None = None
            try:
                post, audit_res, rejection_reason = generate_and_validate_article_slot(
                    client=client,
                    topic=topic,
                    title_hint=title_hint,
                    mode=mode,
                    offer=offer,
                    editorial_brief=editorial_brief,
                    checker=checker,
                    audit_report_path=audit_report_path,
                    use_semantic_audit=True,
                    existing_posts=existing_posts,
                    defer_index=True,
                )
                if not post:
                    if "duplicidade" in rejection_reason.lower() or "similaridade excessiva" in rejection_reason.lower():
                        _log_to_file(
                            settings.repo_root,
                            "duplicate_blocked.log",
                            f"BLOCKED: {editorial_brief.get('title', topic.name)} ({rejection_reason})",
                        )
                        daily_topics.add(topic.slug)
                    LOG.warning("[%s] Artigo rejeitado na auditoria editorial: %s", slot_label, rejection_reason)
                    failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": rejection_reason})

            except ValueError as exc:
                reason = f"Erro no retorno estruturado do Gemini: {exc}"
                LOG.error("[%s] %s", slot_label, reason)
                failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": reason})
            except RuntimeError as exc:
                reason = str(exc)
                LOG.error("[%s] %s", slot_label, reason)
                failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": reason})
                # Se for cota esgotada (429), interrompe as tentativas restantes para não esperar em vão
                if "429" in reason or "cota" in reason.lower() or "limite" in reason.lower():
                    LOG.error("Interrompendo tentativas restantes devido a cota esgotada na API.")
                    break

            if not post:
                LOG.warning("[%s] Tentativa descartada sem publicação.", slot_label)
                continue

            # ── Internal linking contextual ───────────────────────────────────
            related_for_links = get_related_internal_links(
                post_content=post["html"],
                all_posts=existing_posts,
                current_slug=post["slug"],
                limit=3,
                current_tag=post["tag"],
                current_title=post["title"],
                primary_keyword=str(editorial_brief.get("primary_keyword") or ""),
                search_intent=str(editorial_brief.get("search_intent") or ""),
            )
            if related_for_links:
                links_html = "<h3>Recommended Reading</h3><ul>"
                for rel in related_for_links:
                    links_html += f"<li><a href='/{str(rel['url']).lstrip('/')}'>{rel['title']}</a></li>"
                links_html += "</ul>"
                post["html"] += links_html

            cand_norm_slug = normalize_slug(str(post.get("slug") or ""))
            if not cand_norm_slug or cand_norm_slug in existing_slugs_set or cand_norm_slug in daily_slugs:
                dup_msg = f"Slug duplicado bloqueado antes da publicação: '{post.get('slug')}'"
                _log_to_file(settings.repo_root, "duplicate_blocked.log", f"BLOCKED: {dup_msg}")
                LOG.warning("[%s] %s", slot_label, dup_msg)
                daily_topics.add(topic.slug)
                failed_slots.append({"attempt": str(attempt), "topic": topic.name, "reason": dup_msg})
                continue

            # ── Camada de Pinterest SEO: 3 Pins Estratégicos por Post ──────────
            # 1. Educacional (pin_educational)
            # 2. Problema / Solução (pin_problem_solution)
            # 3. Pesquisas e Palavras-chave do Pinterest (pin_seo_search)
            triple_pins = generate_triple_pins(
                topic=topic,
                article_data=post,
                performance_tracker=tracker,
                editorial_brief=editorial_brief,
            )

            # Hero pública: .jpeg
            hero_rel = f"assets/{today.isoformat()}_{post['slug']}.jpeg"
            actual_hero_path = fetch_hero_image(
                settings.pexels_api_key,
                post["image_query"],
                settings.repo_root / "docs" / hero_rel,
            )

            # Galeria adicional (4 fotos) para carrossel e imagens internas do artigo
            gallery_queries = list(post.get("gallery_queries") or [post["image_query"]])
            if post["image_query"] not in gallery_queries:
                gallery_queries.append(post["image_query"])
            try:
                post["gallery"] = fetch_gallery_images(
                    api_key=settings.pexels_api_key,
                    queries=gallery_queries,
                    docs_dir=settings.repo_root / "docs",
                    date_prefix=today.isoformat(),
                    slug=str(post["slug"]),
                    count=4,
                )
            except Exception as gal_exc:
                LOG.warning("[%s] Falha ao buscar galeria extra (não fatal): %s", slot_label, gal_exc)
                post["gallery"] = []

            # Busca fotos verticais nativas (portrait) para composição dos Pins 2:3
            portrait_paths: list[Path] = []
            try:
                portrait_paths = fetch_pin_portrait_images(
                    api_key=settings.pexels_api_key,
                    queries=gallery_queries,
                    out_dir=settings.repo_root / "generated" / "pinterest" / "sources",
                    date_prefix=today.isoformat(),
                    slug=str(post["slug"]),
                    count=3,
                )
            except Exception as port_exc:
                LOG.warning("[%s] Falha ao buscar fotos verticais de Pin (fallback para hero/galeria): %s", slot_label, port_exc)
                portrait_paths = []

            # Gera os 3 Pins verticais 2:3 (1000×1500 JPEG) públicos em docs/assets/pins/
            # priorizando fotos portrait nativas e usando colagem multi-foto + hooks curtos de CTR/Saves.
            gallery_paths = [
                settings.repo_root / "docs" / str(g.get("src", "")).lstrip("/")
                for g in post.get("gallery", [])
                if isinstance(g, dict) and g.get("src")
            ]
            gallery_paths = [p for p in gallery_paths if p.exists()]
            pin_source_pool = portrait_paths + [actual_hero_path] + gallery_paths
            collage_pool = portrait_paths + gallery_paths + [actual_hero_path]

            prepared_pins: list[dict[str, Any]] = []
            for idx, pin_info in enumerate(triple_pins):
                pin_type = pin_info["pin_type"]
                pin_title = pin_info["pin_title"]
                source_img = pin_source_pool[idx % len(pin_source_pool)]
                secondary_imgs = [p for p in collage_pool if p != source_img]
                pin_public_rel = f"assets/pins/{today.isoformat()}_{post['slug']}_{pin_type}.jpeg"
                create_pinterest_image(
                    settings.pexels_api_key,
                    post["image_query"],
                    pin_title,
                    settings.repo_root / "docs" / pin_public_rel,
                    source_image_path=source_img,
                    pin_type=pin_type,
                    tag=post.get("tag", ""),
                    site_brand=settings.site_title,
                    secondary_image_paths=secondary_imgs,
                    overlay_headline=str(pin_info.get("overlay_headline") or ""),
                    overlay_subtitle=str(pin_info.get("overlay_subtitle") or ""),
                    cta_text=str(pin_info.get("cta_text") or ""),
                    preview_bullets=pin_info.get("preview_bullets"),
                )
                prepared_pins.append({**pin_info, "public_rel": pin_public_rel})

            record = publish_post(
                docs_dir=settings.repo_root / "docs",
                base_url=settings.base_url,
                site_title=settings.site_title,
                post=post,
                hero_path_rel=hero_rel,
                run_date=today,
                contact_email=settings.contact_email,
            )
            checker.add_to_index(
                post["title"],
                post["slug"],
                post["meta_description"],
                post["html"],
                keywords=[str(editorial_brief.get("primary_keyword") or "")],
            )
            existing_posts.insert(0, record)
            existing_slugs_set.add(normalize_slug(str(post["slug"])))

            # URL canônica definitiva sem .html
            post_slug = str(record.get("slug") or record["url"]).replace(".html", "").strip().lstrip("/")
            canonical_url = f"{settings.base_url.rstrip('/')}/{post_slug}"

            _log_to_file(settings.repo_root, "published_posts.log", f"Published: {canonical_url} ({mode})")

            # Itera sobre os 3 Pins estratégicos do artigo
            created_pins_for_summary: list[dict[str, str]] = []
            for pin_info in prepared_pins:
                pin_type = pin_info["pin_type"]
                pin_title = pin_info["pin_title"]
                pin_desc = pin_info["pin_description"]
                pin_slot = pin_info["slot_index"]
                pin_intent = pin_info["intent"]
                pin_board = pin_info.get("board", "Home Organization & Storage Solutions")
                pin_kws = pin_info["keywords"]
                pin_public_rel = pin_info["public_rel"]

                # URL com UTM dedicado para rastrear cada um dos 3 pins individualmente
                pinterest_link = f"{settings.base_url}/{post_slug}?utm_source=pinterest&utm_medium=organic_social&utm_campaign={post_slug}&utm_content={pin_info['utm_content']}"

                write_draft_pack(
                    out_dir=settings.repo_root / "generated" / "pinterest",
                    run_date=today,
                    pin_title=pin_title,
                    pin_description=pin_desc,
                    link=pinterest_link,
                    image_path=pin_public_rel,
                    tag=post.get("tag", ""),
                    slot_index=pin_slot,
                    keywords=pin_kws,
                    intent=pin_intent,
                    primary_keyword=pin_info["primary_keyword"],
                    board=pin_board,
                    docs_dir=settings.repo_root / "docs",
                    base_url=settings.base_url,
                    site_title=settings.site_title,
                )

                # Se publicação direta via API estiver ativada
                if settings.pinterest_enable_publish and settings.pinterest_access_token and settings.pinterest_board_id:
                    create_pin(
                        access_token=settings.pinterest_access_token,
                        board_id=settings.pinterest_board_id,
                        title=pin_title,
                        description=pin_desc,
                        link=pinterest_link,
                        image_url=f"{settings.base_url}/{pin_public_rel}",
                        alt_text=post.get("alt_text", post["title"]),
                        log_path=settings.repo_root / "generated" / "logs" / "pinterest.log",
                    )

                # Registra no histórico de aprendizado do Pinterest
                tracker.record_pin(
                    pin_date=today.isoformat(),
                    url=pinterest_link,
                    topic=topic.name,
                    tag=post["tag"],
                    intent=pin_intent,
                    primary_keyword=pin_info["primary_keyword"],
                    title=pin_title,
                )

                time_idx = min(pin_slot, len(PINTEREST_BEST_HOURS_US) - 1)
                publish_hour_str = PINTEREST_BEST_HOURS_US[time_idx]
                created_pins_for_summary.append({
                    "pin_type": pin_type,
                    "title": pin_title,
                    "intent": pin_intent,
                    "publish_time": publish_hour_str,
                    "link": pinterest_link,
                })

            daily_slugs.add(post["slug"])
            daily_topics.add(topic.slug)
            published_count += 1
            recent_topics.append(topic.slug)
            recent_tags.append(post["tag"])
            recent_slugs.append(post["slug"])
            recent_titles.append(post["title"])
            tag_counts[post["tag"]] = int(tag_counts.get(post["tag"], 0)) + 1
            topic_rotation[topic.tag] = int(topic_rotation.get(topic.tag, 0)) + 1

            successful_posts.append({
                "title": post["title"],
                "slug": post["slug"],
                "url": canonical_url,
                "tag": post["tag"],
                "board": triple_pins[0].get("board", "Home Organization & Storage Solutions"),
                "pins": created_pins_for_summary,
            })

            LOG.info(
                "[%s] ✓ Publicado com sucesso: '%s' | 3 Pins gerados",
                slot_label,
                post["title"],
            )

        except Exception:
            LOG.exception("[%s] Erro inesperado na tentativa", slot_label)
            failed_slots.append({"attempt": str(attempt), "topic": topic.name if topic else "N/A", "reason": "Erro inesperado de execução"})

    state.update(
        {
            "runs": int(state.get("runs", 0)) + 1,
            "recent_topics": recent_topics[-50:],
            "recent_tags": recent_tags[-50:],
            "recent_slugs": recent_slugs[-100:],
            "recent_titles": recent_titles[-60:],
            "tag_counts": tag_counts,
            "topic_rotation": topic_rotation,
            "last_run": today.isoformat(),
        }
    )
    save_state(state_path, state)

    # Exibe resumo detalhado
    _write_execution_summary(
        today_str=today.isoformat(),
        target_posts=target_posts,
        successful_posts=successful_posts,
        failed_slots=failed_slots,
    )


if __name__ == "__main__":
    main()
